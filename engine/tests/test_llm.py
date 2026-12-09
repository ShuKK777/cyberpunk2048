import json
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "examples"))

from cp2048 import Perception, RulePolicy  # noqa: E402
from cp2048.llm import (AcceleratedModel, AdaptiveLimiter, FakeModel, Hedger, LLMPolicy, MicroBatcher,  # noqa: E402
                        Overloaded, ResponseCache, SingleFlight, extract_json, request_key, rule_answerer)
from toy_world import CATALOG, company_rule  # noqa: E402


def req(text, **kw):
    return {"messages": [{"role": "user", "content": text}], "temperature": 0, **kw}


def companies(n, year=2030):
    return [Perception(f"C{i}", "company", year, {"me": {"style": "fast"}}) for i in range(n)]


class CacheTest(unittest.TestCase):
    def test_key_ignores_transport_fields(self):
        self.assertEqual(request_key(req("x")), request_key(req("x", stream=True, user="u", timeout=3)))
        self.assertNotEqual(request_key(req("x")), request_key(req("y")))

    def test_lru_and_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "cache.jsonl"
            cache = ResponseCache(capacity=2, path=path)
            for k in "abc":
                cache.put(k, k.upper())
            self.assertIsNone(cache.get("a"))
            self.assertEqual(cache.get("c"), "C")
            again = ResponseCache(capacity=10, path=path)
            self.assertEqual(again.get("a"), "A")

    def test_single_flight_merges(self):
        flight, calls = SingleFlight(), []
        gate = threading.Event()

        def slow():
            calls.append(1)
            gate.wait(1)
            return "done"

        with ThreadPoolExecutor(8) as pool:
            futures = [pool.submit(flight.do, "k", slow) for _ in range(8)]
            time.sleep(0.1)
            gate.set()
            results = [f.result() for f in futures]
        self.assertEqual(results, ["done"] * 8)
        self.assertEqual(len(calls), 1)
        self.assertEqual(flight.shared, 7)


class LimiterTest(unittest.TestCase):
    def test_overload_halves_once_per_epoch(self):
        lim = AdaptiveLimiter(start=16)
        permits = [lim.acquire() for _ in range(4)]
        for p in permits:
            p.mark("overload")
            lim.release(p)
        self.assertEqual(lim.limit, 8)
        self.assertEqual(lim.decreases, 1)

    def test_grows_when_busy(self):
        lim = AdaptiveLimiter(start=2, maximum=10)
        for _ in range(20):
            p = lim.acquire()
            lim.release(p)
        self.assertGreater(lim.limit, 2)
        self.assertLessEqual(lim.limit, 10)

    def test_never_exceeds_limit(self):
        lim, lock, live, peak = AdaptiveLimiter(start=3, maximum=3), threading.Lock(), [0], [0]

        def work():
            with lim.permit():
                with lock:
                    live[0] += 1
                    peak[0] = max(peak[0], live[0])
                time.sleep(0.01)
                with lock:
                    live[0] -= 1

        with ThreadPoolExecutor(16) as pool:
            list(pool.map(lambda _: work(), range(40)))
        self.assertLessEqual(peak[0], 3)

    def test_timeout(self):
        lim = AdaptiveLimiter(start=1, maximum=1)
        held = lim.acquire()
        self.assertIsNone(lim.acquire(timeout=0.05))
        lim.release(held)


class HedgeAndBatchTest(unittest.TestCase):
    def test_backup_wins_on_slow_primary(self):
        hedger, n = Hedger(delay=0.02, budget=1.0, burst=5), [0]
        lock = threading.Lock()

        def attempt():
            with lock:
                n[0] += 1
                first = n[0] == 1
            time.sleep(0.5 if first else 0.01)
            return "ok"

        t0 = time.time()
        self.assertEqual(hedger.call(attempt), "ok")
        self.assertLess(time.time() - t0, 0.3)
        self.assertEqual((hedger.backups, hedger.backup_wins), (1, 1))
        hedger.close()

    def test_no_budget_no_backup(self):
        hedger = Hedger(delay=0.01, budget=0.0)
        self.assertEqual(hedger.call(lambda: time.sleep(0.05) or "ok"), "ok")
        self.assertEqual(hedger.backups, 0)
        hedger.close()

    def test_micro_batcher_keeps_order(self):
        sizes = []

        def send_many(requests):
            sizes.append(len(requests))
            return [r["messages"][0]["content"].upper() for r in requests]

        batcher = MicroBatcher(send_many, max_items=8, max_wait=0.02)
        with ThreadPoolExecutor(20) as pool:
            out = list(pool.map(lambda i: batcher.complete(req(f"x{i}")), range(40)))
        batcher.close()
        self.assertEqual(out, [f"X{i}" for i in range(40)])
        self.assertLess(len(sizes), 40)
        self.assertLessEqual(max(sizes), 8)


class AcceleratedModelTest(unittest.TestCase):
    def test_cache_and_merge(self):
        fake = FakeModel(lambda r: "a", latency=0.05)
        model = AcceleratedModel(fake, cache=ResponseCache())
        with ThreadPoolExecutor(10) as pool:
            list(pool.map(lambda _: model.complete(req("same")), range(10)))
        model.complete(req("same"))
        self.assertEqual(fake.calls, 1)
        r = model.report()
        self.assertEqual(r["cache_hits"] + r["merged"], 10)

    def test_sampled_requests_not_cached(self):
        fake = FakeModel(lambda r: "a")
        model = AcceleratedModel(fake, cache=ResponseCache())
        model.complete({**req("x"), "temperature": 0.8})
        model.complete({**req("x"), "temperature": 0.8})
        self.assertEqual(fake.calls, 2)

    def test_overload_retries_and_succeeds(self):
        fake = FakeModel(lambda r: "a", latency=0.02, capacity=4)
        model = AcceleratedModel(fake, limiter=AdaptiveLimiter(start=16), backoff=0.01, retries=8,
                                 merge_identical=False)
        with ThreadPoolExecutor(32) as pool:
            out = list(pool.map(lambda i: model.complete(req(str(i))), range(64)))
        self.assertEqual(out, ["a"] * 64)
        self.assertGreater(model.report()["overloads"], 0)

    def test_gives_up_after_retries(self):
        class Always:
            def complete(self, r):
                raise Overloaded("busy", retry_after=0)

        with self.assertRaises(Overloaded):
            AcceleratedModel(Always(), retries=2).complete(req("x"))


class LLMPolicyTest(unittest.TestCase):
    def test_extract_json(self):
        self.assertEqual(extract_json('好的 ```json\n{"a": {"b": "}"}}\n``` 完'), {"a": {"b": "}"}})
        with self.assertRaises(ValueError):
            extract_json("没有 JSON")

    def test_decisions_match_rule(self):
        fake = FakeModel(rule_answerer(company_rule))
        policy = LLMPolicy(fake, agents_per_call=4)
        out = policy.decide(companies(10), CATALOG)
        self.assertEqual(sorted(out), [f"C{i}" for i in range(10)])
        self.assertEqual(fake.calls, 3)
        self.assertEqual(policy.fallbacks, 0)
        self.assertEqual({i.action for i in out["C0"]}, {"spend", "allocate"})

    def test_bad_answers_fall_back(self):
        policy = LLMPolicy(FakeModel(lambda r: "我拒绝回答"), fallback=RulePolicy(company_rule))
        out = policy.decide(companies(3), CATALOG)
        self.assertEqual(len(out), 3)
        self.assertEqual(policy.fallbacks, 3)
        self.assertTrue(policy.errors)

    def test_missing_agent_falls_back(self):
        answer = json.dumps({"decisions": [{"agent_id": "C0", "actions": []}, {"agent_id": "X", "actions": []}]})
        policy = LLMPolicy(FakeModel(lambda r: answer), fallback=RulePolicy(company_rule), agents_per_call=3)
        out = policy.decide(companies(3), CATALOG)
        self.assertEqual(out["C0"], [])
        self.assertNotIn("X", out)
        self.assertEqual(policy.fallbacks, 2)

    def test_system_prompt_is_stable(self):
        policy = LLMPolicy(FakeModel(lambda r: ""))
        a = policy.build_request("company", companies(2, 2030), CATALOG)
        b = policy.build_request("company", companies(2, 2031), CATALOG)
        self.assertEqual(a["messages"][0], b["messages"][0])
        self.assertNotEqual(a["messages"][1], b["messages"][1])

    def test_llm_company_in_toy_world(self):
        import toy_world
        engine = toy_world.build(2)
        policy = LLMPolicy(AcceleratedModel(FakeModel(rule_answerer(company_rule)), cache=ResponseCache()),
                           fallback=RulePolicy(company_rule))
        engine.take_over("B2", policy)
        engine.run(5)
        self.assertEqual(policy.requests, 5)
        self.assertEqual(policy.fallbacks, 0)
        self.assertTrue(all(not r.rejected for r in engine.history))


if __name__ == "__main__":
    unittest.main()
