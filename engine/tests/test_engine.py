import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "examples"))

from cp2048 import (ActionCatalog, ActionIntent, ActionSpec, Effect, EffectRegistry, Engine, Param,  # noqa: E402
                    RulePolicy, TickFailed, World, add_to, replay, run_many)
import toy_world  # noqa: E402


def tiny_engine(rule, invariant=None, seed=0):
    world = World(year=2030, seed=seed, globals={"total": 0.0})
    for name in ("a", "b"):
        world.add_agent(name, "company", cash=10.0)
    catalog = ActionCatalog([ActionSpec("pay", "付钱", ("company",), {"amount": Param("number", "", 0, 100)})])
    effects = EffectRegistry()
    effects.register("cash", add_to("agent.cash"))
    effects.register("total", add_to("global.total"))

    def resolve_pay(intent, w):
        amount = intent.kwargs["amount"]
        return [Effect("cash", intent.agent_id, {"amount": -amount}), Effect("total", "", {"amount": amount})]

    return Engine(world=world, catalog=catalog, effects=effects, perceive=lambda w, a: {"cash": w.agents[a].data["cash"]},
                  policies={"company": RulePolicy(rule)}, resolvers={"pay": resolve_pay},
                  invariants=[invariant] if invariant else [])


class CatalogTest(unittest.TestCase):
    def test_validation(self):
        catalog = toy_world.CATALOG
        ok = ActionIntent.make("A1", "spend", {"talent": 0.3, "compute": 0.3})
        self.assertIsNone(catalog.validate(ok, "company"))
        self.assertIsNotNone(catalog.validate(ok, "country"))
        self.assertIsNotNone(catalog.validate(ActionIntent.make("A1", "spend", {"talent": 2, "compute": 0}), "company"))
        self.assertIsNotNone(catalog.validate(ActionIntent.make("A1", "spend", {"talent": 0.1}), "company"))
        self.assertIsNotNone(catalog.validate(ActionIntent.make("A1", "fly", {}), "company"))
        self.assertIn("spend", catalog.to_prompt("company"))
        self.assertNotIn("spend", catalog.to_prompt("country"))

    def test_intent_roundtrip(self):
        intent = ActionIntent.make("A1", "spend", {"talent": 0.3, "compute": 0.2}, reason="x")
        self.assertEqual(ActionIntent.from_dict(intent.to_dict()), intent)


class EngineTest(unittest.TestCase):
    def test_effects_apply(self):
        engine = tiny_engine(lambda p, rng: [ActionIntent.make(p.agent_id, "pay", {"amount": 3})])
        record = engine.step()
        self.assertEqual(engine.world.year, 2031)
        self.assertEqual(engine.world.agents["a"].data["cash"], 7.0)
        self.assertEqual(engine.world.globals["total"], 6.0)
        self.assertEqual(len(record.accepted), 2)

    def test_invalid_intent_rejected_not_fatal(self):
        engine = tiny_engine(lambda p, rng: [ActionIntent.make(p.agent_id, "pay", {"amount": 500}),
                                             ActionIntent.make("someone_else", "pay", {"amount": 1})])
        record = engine.step()
        self.assertEqual(len(record.accepted), 0)
        self.assertEqual(len(record.rejected), 4)
        self.assertEqual(engine.world.agents["a"].data["cash"], 10.0)

    def test_invariant_rolls_back_whole_year(self):
        def broke(w):
            return "现金为负" if any(w.agents[a].data["cash"] < 0 for a in w.ids()) else None

        engine = tiny_engine(lambda p, rng: [ActionIntent.make(p.agent_id, "pay", {"amount": 6})], broke)
        engine.step()
        digest = engine.world.digest()
        with self.assertRaises(TickFailed):
            engine.step()
        self.assertEqual(engine.world.year, 2031)
        self.assertEqual(engine.world.digest(), digest)
        self.assertEqual(len(engine.history), 1)

    def test_same_seed_same_world(self):
        a, b, c = toy_world.build(3), toy_world.build(3), toy_world.build(4)
        for e in (a, b, c):
            e.run(12)
        self.assertEqual(a.world.digest(), b.world.digest())
        self.assertNotEqual(a.world.digest(), c.world.digest())

    def test_parallel_and_serial_policies_agree(self):
        a, b = toy_world.build(5), toy_world.build(5)
        b.parallel_policies = False
        a.run(8)
        b.run(8)
        self.assertEqual(a.world.digest(), b.world.digest())

    def test_replay_matches(self):
        original = toy_world.build(11)
        original.run(15)
        mismatches = replay(toy_world.build(11), original)
        self.assertEqual([m for m in mismatches if m[1] != m[2]], [])

    def test_save_log(self):
        engine = toy_world.build(1)
        engine.run(3)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "log.jsonl"
            engine.save_log(path)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 3)

    def test_run_many_serial_equals_parallel(self):
        serial = run_many(toy_world.build, toy_world.summarize, range(4), 2040, workers=1)
        parallel = run_many(toy_world.build, toy_world.summarize, range(4), 2040, workers=2)
        self.assertEqual(serial, parallel)

    def test_toy_world_export_control_effect(self):
        free = run_many(lambda s: toy_world.build(s, controls=False), toy_world.summarize, range(6), 2055, workers=1)
        ctrl = run_many(lambda s: toy_world.build(s, controls=True), toy_world.summarize, range(6), 2055, workers=1)
        self.assertGreater(sum(r["us_share"] for r in ctrl), sum(r["us_share"] for r in free))


if __name__ == "__main__":
    unittest.main()
