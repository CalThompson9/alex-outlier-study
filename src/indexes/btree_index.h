#pragma once
#include "common.h"
#include "stx/btree_map.h"

template <class K, class P, int PageSize, bool Binary>
struct BTreeTraits {
  static const bool selfverify = false;
  static const bool debug = false;
  static const int leafslots = std::max<int>(8, PageSize / (sizeof(K) + sizeof(P)));
  static const int innerslots = std::max<int>(8, PageSize / (sizeof(K) + sizeof(void*)));
  static const size_t binsearch_threshold = Binary ? 0 : size_t(1) << 30;
};

template <class K, class P, int PageSize, bool Binary>
class BTreeIndex {
 public:
  using Traits = BTreeTraits<K, P, PageSize, Binary>;
  using Tree = stx::btree_map<K, P, std::less<K>, Traits>;

  void bulk_load(std::vector<std::pair<K, P>>& v) { tree_.bulk_load(v.begin(), v.end()); }
  const P* find(K key) {
    auto it = tree_.find(key);
    return it == tree_.end() ? nullptr : &it.data();
  }
  void insert(K key, const P& p) { tree_.insert(key, p); }

  size_t index_bytes() const {
    return tree_.get_stats().innernodes *
           (8 + Traits::innerslots * sizeof(K) + (Traits::innerslots + 1) * sizeof(void*));
  }
  size_t data_bytes() const {
    return tree_.get_stats().leaves * (24 + Traits::leafslots * (sizeof(K) + sizeof(P)));
  }

 private:
  Tree tree_;
};
