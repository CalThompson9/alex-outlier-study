#pragma once
#include "common.h"
#include "core/alex.h"

template <class K, class P>
class AlexIndex {
 public:
  using Tree = alex::Alex<K, P>;

  void bulk_load(std::vector<std::pair<K, P>>& v) { tree_.bulk_load(v.data(), int(v.size())); }
  const P* find(K key) const { return tree_.get_payload(key); }
  void insert(K key, const P& p) { tree_.insert(key, p); }

  size_t index_bytes() const { return size_t(tree_.model_size()); }
  size_t data_bytes() const { return size_t(tree_.data_size()); }
  Tree& tree() { return tree_; }

 private:
  Tree tree_;
};
