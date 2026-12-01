#include <iomanip>
#include <map>
#include <sstream>
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#elif defined(__linux__)
#include <sched.h>
#endif

#include "common.h"
#include "benchmark/flags.h"
#include "benchmark/utils.h"
#include "indexes/alex_index.h"
#include "indexes/btree_index.h"

using Key = KEY_TYPE;
using Value = uint64_t;

struct Config {
  std::map<std::string, std::string> flags;
  std::string str(const std::string& k, const std::string& d) const { return get_with_default(flags, k, d); }
  double num(const std::string& k, double d) const {
    return get_boolean_flag(flags, k) ? std::stod(str(k, "")) : d;
  }
  size_t count(const std::string& k, double d) const { return size_t(num(k, d)); }
};

void pin_to_core(int core) {
  if (core < 0) return;
#ifdef _WIN32
  SetThreadAffinityMask(GetCurrentThread(), DWORD_PTR(1) << core);
  SetPriorityClass(GetCurrentProcess(), HIGH_PRIORITY_CLASS);
#elif defined(__linux__)
  cpu_set_t set;
  CPU_ZERO(&set);
  CPU_SET(core, &set);
  sched_setaffinity(0, sizeof(set), &set);
#endif
}

class Json {
 public:
  template <class T>
  void add(const std::string& k, T v) {
    if (!first_) out_ << ", ";
    first_ = false;
    out_ << '"' << k << "\": ";
    write(v);
  }
  template <class T>
  void list(const std::string& k, const std::vector<T>& v) {
    if (!first_) out_ << ", ";
    first_ = false;
    out_ << '"' << k << "\": [";
    for (size_t i = 0; i < v.size(); i++) out_ << (i ? ", " : "") << v[i];
    out_ << ']';
  }
  std::string done() { return "{" + out_.str() + "}"; }

 private:
  void write(const std::string& s) { out_ << '"' << s << '"'; }
  void write(double d) { out_ << std::setprecision(12) << d; }
  void write(size_t n) { out_ << n; }
  void write(int n) { out_ << n; }
  std::ostringstream out_;
  bool first_ = true;
};

int log2_bucket(int64_t err) {
  int b = 0;
  while (err > 0) {
    err >>= 1;
    b++;
  }
  return b;
}

template <class I>
void report_structure(Json& json, I&, const std::string&) {}

void report_structure(Json& json, AlexIndex<Key, Value>& index, const std::string& prefix) {
  using Tree = AlexIndex<Key, Value>::Tree;
  using Data = Tree::data_node_type;
  using Model = Tree::model_node_type;
  auto& tree = index.tree();
  std::vector<double> sizes;
  std::vector<size_t> errors(40);
  double depth_sum = 0;
  size_t keys = 0, inner = 0, max_inner_bytes = 0, max_inner_fanout = 0;
  int max_depth = 0, expansions = tree.stats_.num_expand_and_scales;
  Tree::NodeIterator it(&tree);
  for (; !it.is_end(); it.next()) {
    auto* node = it.current();
    if (!node->is_leaf_) {
      inner++;
      auto* model = static_cast<Model*>(node);
      max_inner_bytes = std::max(max_inner_bytes, size_t(model->node_size()));
      max_inner_fanout = std::max(max_inner_fanout, size_t(model->num_children_));
      continue;
    }
    auto* leaf = static_cast<Data*>(node);
    sizes.push_back(double(leaf->data_size()));
    depth_sum += double(leaf->level_) * leaf->num_keys_;
    keys += size_t(leaf->num_keys_);
    max_depth = std::max<int>(max_depth, leaf->level_);
    expansions += leaf->num_resizes_;
    for (int i = 0; i < leaf->data_capacity_; i++)
      if (leaf->check_exists(i))
        errors[size_t(log2_bucket(std::abs(leaf->predict_position(leaf->get_key(i)) - i)))]++;
  }
  std::sort(sizes.begin(), sizes.end());
  json.add(prefix + "avg_depth", depth_sum / double(keys));
  json.add(prefix + "max_depth", max_depth);
  json.add(prefix + "inner_nodes", inner);
  json.add(prefix + "max_inner_bytes", max_inner_bytes);
  json.add(prefix + "max_inner_fanout", max_inner_fanout);
  json.add(prefix + "root_fanout",
           tree.root_node_->is_leaf_ ? size_t(0) : size_t(static_cast<Model*>(tree.root_node_)->num_children_));
  json.add(prefix + "data_nodes", sizes.size());
  json.add(prefix + "min_dn_bytes", sizes.front());
  json.add(prefix + "median_dn_bytes", sizes[sizes.size() / 2]);
  json.add(prefix + "max_dn_bytes", sizes.back());
  json.list(prefix + "errors", errors);
  json.add(prefix + "expand_scale", expansions);
  json.add(prefix + "expand_retrain", int(tree.stats_.num_expand_and_retrains));
  json.add(prefix + "split_sideways", int(tree.stats_.num_sideways_splits));
  json.add(prefix + "split_downwards", int(tree.stats_.num_downward_splits));
}

template <class I>
void run(I& index, const Config& cfg) {
  size_t total = cfg.count("total", 200e6), init = cfg.count("init", 100e6);
  std::vector<Key> keys(total);
  if (!load_binary_data(keys.data(), int(total), cfg.str("keys", ""))) throw std::runtime_error("cannot read keys");

  Json json;
  {
    std::vector<std::pair<Key, Value>> values(init);
    for (size_t i = 0; i < init; i++) values[i] = {keys[i], i};
    std::sort(values.begin(), values.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
    index.bulk_load(values);
  }
  json.add("init_index_bytes", index.index_bytes());
  json.add("init_data_bytes", index.data_bytes());
  bool structure = cfg.count("structure", 0) != 0;
  if (structure) report_structure(json, index, "init_");

  size_t reads = cfg.count("reads", 1), inserts = cfg.count("inserts", 0);
  double limit = cfg.num("seconds", 60);
  size_t cycles = std::max<size_t>(1, 1'000'000 / (reads + inserts));

  size_t next = init, ops = 0, found = 0, lookups = 0;
  uint64_t sum = 0;
  double elapsed = 0;
  std::vector<Key> probe;
  uint64_t zipf_seed = 7;

  while (elapsed < limit) {
    size_t batch_cycles = inserts ? std::min(cycles, (total - next) / inserts) : cycles;
    if (batch_cycles == 0) break;
    size_t batch_reads = batch_cycles * reads;
    ScrambledZipfianGenerator zipf{int(next)};
    zipf.gen_.seed(zipf_seed++);
    probe.resize(batch_reads);
    for (auto& k : probe) k = keys[size_t(zipf.nextValue())];
    size_t r = 0;
    auto start = Clock::now();
    for (size_t c = 0; c < batch_cycles; c++) {
      for (size_t i = 0; i < reads; i++, r++) {
        if (auto* p = index.find(probe[r])) {
          sum += *p;
          found++;
        }
      }
      for (size_t i = 0; i < inserts; i++, next++) index.insert(keys[next], next);
    }
    elapsed += seconds_since(start);
    ops += batch_cycles * (reads + inserts);
    lookups += batch_reads;
  }

  if (found != lookups) throw std::runtime_error("lookup misses: " + std::to_string(lookups - found));
  json.add("ops", ops);
  json.add("seconds", elapsed);
  json.add("mops", double(ops) / elapsed / 1e6);
  json.add("inserted", next - init);
  json.add("index_bytes", index.index_bytes());
  json.add("data_bytes", index.data_bytes());
  json.add("checksum", std::to_string(sum));
  if (structure) report_structure(json, index, "end_");
  std::cout << json.done() << std::endl;
}

template <template <class, class, int> class Tree>
void run_paged(const Config& cfg, int page) {
  auto go = [&](auto index) { run(index, cfg); };
  if (page == 128) go(Tree<Key, Value, 128>());
  else if (page == 256) go(Tree<Key, Value, 256>());
  else if (page == 512) go(Tree<Key, Value, 512>());
  else if (page == 1024) go(Tree<Key, Value, 1024>());
  else if (page == 2048) go(Tree<Key, Value, 2048>());
  else if (page == 4096) go(Tree<Key, Value, 4096>());
  else if (page == 8192) go(Tree<Key, Value, 8192>());
  else if (page == 16384) go(Tree<Key, Value, 16384>());
  else if (page == 32768) go(Tree<Key, Value, 32768>());
  else if (page == 65536) go(Tree<Key, Value, 65536>());
  else throw std::runtime_error("unsupported page size");
}

template <class K, class P, int Page>
using BTreeBinary = BTreeIndex<K, P, Page, true>;
template <class K, class P, int Page>
using BTreeLinear = BTreeIndex<K, P, Page, false>;

int main(int argc, char** argv) {
  Config cfg{parse_flags(argc, argv)};
  pin_to_core(int(cfg.num("core", -1)));
  std::string name = cfg.str("index", "alex");
  int page = int(cfg.num("page", 1024));
  try {
    if (name == "alex") {
      AlexIndex<Key, Value> index;
      run(index, cfg);
    } else if (name == "btree") {
      if (cfg.str("search", "binary") == "linear") run_paged<BTreeLinear>(cfg, page);
      else run_paged<BTreeBinary>(cfg, page);
    } else {
      std::cerr << "unknown index " << name << std::endl;
      return 1;
    }
  } catch (const std::exception& e) {
    std::cerr << "error: " << e.what() << std::endl;
    return 1;
  }
}
