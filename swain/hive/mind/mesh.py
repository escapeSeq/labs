from __future__ import annotations

import heapq


class MeshRouter:
    """Simplified OLSR/BATMAN: HELLO + 2-hop MPRs + Dijkstra toward the ground station.

    Links are only as good as the last HELLO that proved them. A drone that
    flies out of earshot of the ground station stops claiming a route to it
    within a couple of hello periods, which is what lets the rest of the swarm
    tell the difference between a working link home and one it merely used to
    have.
    """

    GS_ID = -1

    def __init__(self, drone_id: int, relay_battery_min: float, link_ttl_s: float = 2.0) -> None:
        self.drone_id = drone_id
        self.relay_battery_min = relay_battery_min
        self.link_ttl_s = float(link_ttl_s)
        self.neighbors: dict[int, float] = {}
        self.two_hop: dict[int, set[int]] = {}
        self.mprs: set[int] = set()
        self.links: dict[tuple[int, int], float] = {}
        self.battery: dict[int, float] = {}
        self.relay_volunteers: set[int] = set()
        self.next_hop: int | None = None
        self.hops_to_gs: int | None = None
        self.i_am_relay = False
        self.clock = 0.0

    def note_link(self, a: int, b: int, now: float) -> None:
        self.links[(min(int(a), int(b)), max(int(a), int(b)))] = float(now)
        self.clock = max(self.clock, float(now))

    def hears_base(self, now: float) -> None:
        """This drone has the ground station in range right now."""
        self.note_link(self.drone_id, self.GS_ID, now)

    def hello(self, neighbor_ids: list[int], my_battery: float, now: float) -> dict:
        self.clock = max(self.clock, float(now))
        self.neighbors = {nid: now for nid in neighbor_ids}
        self.battery[self.drone_id] = my_battery
        volunteer = my_battery >= self.relay_battery_min
        if volunteer:
            self.relay_volunteers.add(self.drone_id)
        else:
            self.relay_volunteers.discard(self.drone_id)
        for nid in neighbor_ids:
            self.note_link(self.drone_id, nid, now)
        self._select_mprs()
        return {
            "from": self.drone_id,
            "neighbors": neighbor_ids,
            "battery": my_battery,
            "relay": volunteer,
            "mprs": list(self.mprs),
            "gs": self.hops_to_gs,
        }

    def on_hello(self, payload: dict, hears_gs: bool, now: float) -> None:
        src = int(payload["from"])
        self.neighbors[src] = now
        self.two_hop[src] = set(payload.get("neighbors", [])) - {self.drone_id}
        self.battery[src] = float(payload.get("battery", 0.0))
        if payload.get("relay"):
            self.relay_volunteers.add(src)
        else:
            self.relay_volunteers.discard(src)
        self.note_link(self.drone_id, src, now)
        for n in payload.get("neighbors", []):
            self.note_link(src, int(n), now)
        if hears_gs:
            # The sender is the one within reach of base, not this drone.
            self.note_link(src, self.GS_ID, now)
        self._select_mprs()
        self._route()

    def fail_node(self, node_id: int) -> None:
        self.neighbors.pop(node_id, None)
        self.two_hop.pop(node_id, None)
        self.relay_volunteers.discard(node_id)
        self.links = {pair: seen for pair, seen in self.links.items() if node_id not in pair}
        self._route()

    @property
    def topology(self) -> dict[int, set[int]]:
        """Links still young enough to be believed."""
        cut = self.clock - self.link_ttl_s
        graph: dict[int, set[int]] = {}
        stale = []
        for pair, seen in self.links.items():
            if seen < cut:
                stale.append(pair)
                continue
            a, b = pair
            graph.setdefault(a, set()).add(b)
            graph.setdefault(b, set()).add(a)
        for pair in stale:
            self.links.pop(pair, None)
        return graph

    def _select_mprs(self) -> None:
        covered: set[int] = set()
        self.mprs = set()
        two = {n for hops in self.two_hop.values() for n in hops if n not in self.neighbors}
        candidates = sorted(self.neighbors, key=lambda n: -len(self.two_hop.get(n, set()) & two))
        for cand in candidates:
            gain = self.two_hop.get(cand, set()) & two - covered
            if gain:
                self.mprs.add(cand)
                covered |= gain
            if covered >= two:
                break

    def _route(self) -> None:
        graph = self.topology
        if self.GS_ID not in graph:
            self.next_hop = None
            self.hops_to_gs = None
            return
        dist = {self.drone_id: 0}
        prev: dict[int, int] = {}
        heap = [(0, self.drone_id)]
        seen: set[int] = set()
        while heap:
            d, u = heapq.heappop(heap)
            if u in seen:
                continue
            seen.add(u)
            if u == self.GS_ID:
                break
            for v in graph.get(u, ()):
                cost = 1.0
                if v in self.relay_volunteers:
                    cost = 0.6
                batt = self.battery.get(v, 0.5)
                cost *= 1.4 - 0.4 * batt
                nd = d + cost
                if nd < dist.get(v, 1e9):
                    dist[v] = nd
                    prev[v] = u
                    heapq.heappush(heap, (nd, v))
        if self.GS_ID not in prev and self.drone_id != self.GS_ID:
            self.next_hop = None
            self.hops_to_gs = None
            return
        hop = self.GS_ID
        hops = 0
        while prev.get(hop) is not None and prev[hop] != self.drone_id:
            hop = prev[hop]
            hops += 1
            if hops > 64:
                break
        self.next_hop = hop if hop != self.drone_id else self.GS_ID
        self.hops_to_gs = hops + 1

    def snapshot(self) -> dict:
        return {
            "neighbors": list(self.neighbors),
            "mprs": list(self.mprs),
            "next_hop": self.next_hop,
            "hops_to_gs": self.hops_to_gs,
            "relay": self.i_am_relay,
        }
