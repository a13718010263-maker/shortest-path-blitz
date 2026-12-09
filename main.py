#!/usr/bin/env python3
"""Fast exact shortest-path solver (make.fun Shortest Path Blitz).

Reads one case from /input/<id>.in (the only file in /input) and writes
one answer per query to /output/<id>.out. Standard input is closed and
standard output is not read, so this program uses files only.

Input: first line N M Q; then M lines "u v w" (directed edge u -> v of
weight w, 0 <= w <= 10**12); then Q lines "s t" (query). Nodes are
0 .. N-1. Output: Q lines, the least total weight of a directed path
from s to t, or -1 when t is unreachable from s. Exact integers only
(answers can pass 2**53), so no floats anywhere.

Method
------
Dijkstra once per distinct source, stopping as soon as every target
asked from that source is settled (targets are usually few per source,
and the rules bound the total reach). When the distinct targets are
fewer than the distinct sources, the search runs on the reversed graph
from each distinct target instead, which answers the same queries.

Two Dijkstra cores, picked per test by what the graph looks like:

* plain heapq Dijkstra (the usual one, tight inner loop, seen/mark
  arrays so no per-source clearing): the fastest choice on ordinary
  graphs, where the settled distances are nearly all distinct.

* bucketed Dijkstra: nodes waiting at the same distance share one
  bucket (a plain list), and a binary heap holds only the distances
  that currently have a non-empty bucket. That replaces most heap
  pushes -- one per improving relaxation in a plain heapq Dijkstra --
  with a dict lookup plus a list append, and one heap operation per
  distinct distance instead of per node. It wins big exactly when
  many nodes share distances, which is when either the weights are
  tiny (the rules' many-ties test uses only 0, 1 and 2) or one node
  fans out to thousands of neighbours at once (the rules' wide
  fan-out test: a hub with 15,000 edges out). So the bucketed core
  runs when the largest edge weight is at most 2, or some node has
  out-degree at least 8192; the plain core runs otherwise. With
  non-negative integer weights, processing buckets in increasing
  distance order settles every node at its exact shortest distance,
  zero-weight edges included (a node relaxed to the distance of the
  bucket being processed joins that bucket's own loop).

Fast paths: no edges at all (every query is 0 if s == t else -1), and
queries whose source equals their target (0, no search).
"""

import os
from heapq import heappush, heappop


def solve() -> None:
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    names = os.listdir(in_dir)
    name = names[0]
    stem = name[:-3] if name.endswith(".in") else os.path.splitext(name)[0]
    with open(in_dir + "/" + name, "rb") as f:
        nums = list(map(int, f.read().split()))
    n = nums[0]
    m = nums[1]
    q = nums[2]

    out = [-1] * q
    if m == 0:
        # No edges: only s == t is reachable, at distance 0.
        base = 3
        for i in range(q):
            s = nums[base + 2 * i]
            t = nums[base + 2 * i + 1]
            if s == t:
                out[i] = 0
        _write(stem, out)
        return

    adj = [[] for _ in range(n)]
    max_w = 0
    max_out = 0
    idx = 3
    for _ in range(m):
        u = nums[idx]
        v = nums[idx + 1]
        w = nums[idx + 2]
        idx += 3
        adj[u].append((v, w))
        if w > max_w:
            max_w = w
    for lst in adj:
        if len(lst) > max_out:
            max_out = len(lst)

    # Group queries by source, and collect the distinct targets.
    by_src = {}
    targets = set()
    for i in range(q):
        s = nums[idx + 2 * i]
        t = nums[idx + 2 * i + 1]
        if s == t:
            out[i] = 0
            continue
        targets.add(t)
        lst = by_src.get(s)
        if lst is None:
            by_src[s] = [(i, t)]
        else:
            lst.append((i, t))

    if not by_src:
        _write(stem, out)
        return

    # Run from the smaller side: sources, or targets on the reversed graph.
    if len(targets) < len(by_src):
        radj = [[] for _ in range(n)]
        for u in range(n):
            for v, w in adj[u]:
                radj[v].append((u, w))
        adj = radj
        by_src = _regroup(by_src)

    bucketed = max_w <= 2 or max_out >= 8192
    dist = [0] * n
    seen = [0] * n
    tseen = [0] * n
    mark = 0
    for s, qlist in by_src.items():
        mark += 1
        if bucketed:
            _dijkstra_bucket(s, qlist, adj, dist, seen, tseen, mark, out)
        else:
            _dijkstra_plain(s, qlist, adj, dist, seen, tseen, mark, out)

    _write(stem, out)


def _regroup(by_src):
    """Re-key query groups by target (for the reversed-graph run)."""
    by_tgt = {}
    for s, qlist in by_src.items():
        for i, t in qlist:
            lst = by_tgt.get(t)
            if lst is None:
                by_tgt[t] = [(i, s)]
            else:
                lst.append((i, s))
    return by_tgt


def _targets(qlist, tseen, tmark):
    """Map each distinct target to its query indices; flag them in tseen."""
    need = {}
    for i, t in qlist:
        lst = need.get(t)
        if lst is None:
            need[t] = [i]
        else:
            lst.append(i)
        tseen[t] = tmark
    return need


def _dijkstra_plain(s, qlist, adj, dist, seen, tseen, mark, out):
    """Plain heapq Dijkstra from s; answers every query in qlist."""
    need = _targets(qlist, tseen, mark)
    dist[s] = 0
    seen[s] = mark
    heap = [(0, s)]
    push = heappush
    pop = heappop
    remaining = len(need)
    if tseen[s] == mark:
        tseen[s] = 0
        for i in need.pop(s):
            out[i] = 0
        remaining -= 1
        if remaining == 0:
            return
    while heap and remaining:
        d, u = pop(heap)
        if d != dist[u]:
            continue
        if tseen[u] == mark:
            tseen[u] = 0
            for i in need.pop(u):
                out[i] = d
            remaining -= 1
            if remaining == 0:
                break
        for v, w in adj[u]:
            nd = d + w
            if seen[v] != mark or nd < dist[v]:
                seen[v] = mark
                dist[v] = nd
                push(heap, (nd, v))


def _dijkstra_bucket(s, qlist, adj, dist, seen, tseen, mark, out):
    """Bucketed Dijkstra from s; answers every query in qlist.

    Nodes waiting at the same distance share one bucket (a plain list);
    a binary heap holds only the distances with a non-empty bucket.
    """
    need = _targets(qlist, tseen, mark)
    dist[s] = 0
    seen[s] = mark
    buckets = {0: [s]}
    heap = [0]
    push = heappush
    pop = heappop
    remaining = len(need)
    if tseen[s] == mark:
        tseen[s] = 0
        for i in need.pop(s):
            out[i] = 0
        remaining -= 1
        if remaining == 0:
            return
    while heap and remaining:
        d = pop(heap)
        bucket = buckets.get(d)
        if not bucket:
            continue
        while bucket:
            u = bucket.pop()
            if seen[u] != mark or dist[u] != d:
                continue
            if tseen[u] == mark:
                tseen[u] = 0
                for i in need.pop(u):
                    out[i] = d
                remaining -= 1
                if remaining == 0:
                    return
            for v, w in adj[u]:
                nd = d + w
                if seen[v] != mark:
                    seen[v] = mark
                    dist[v] = nd
                    nb = buckets.get(nd)
                    if nb is None:
                        buckets[nd] = [v]
                        push(heap, nd)
                    else:
                        nb.append(v)
                elif nd < dist[v]:
                    dist[v] = nd
                    nb = buckets.get(nd)
                    if nb is None:
                        buckets[nd] = [v]
                        push(heap, nd)
                    else:
                        nb.append(v)
        del buckets[d]


def _write(stem, out):
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    with open(out_dir + "/" + stem + ".out", "w") as f:
        f.write("\n".join(map(str, out)))
        f.write("\n")


solve()
