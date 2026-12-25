"""Characterize the existing SQLite behavior without a trained model."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import db


class DecisionStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db_path = patch.object(db, "DB_PATH", Path(self.temp.name) / "test.db")
        self.db_path.start()
        self.addCleanup(self.db_path.stop)
        db.init_db()

    @staticmethod
    def item(transaction_id, amount=50, score=0.75, alert=True):
        return (
            {"Amount": amount, "V1": 0.0},
            {"transaction_id": transaction_id, "anomaly_score": score,
             "alert": alert, "model_version": "model-1", "rule_version": 1},
        )

    def test_save_and_audit_lookup(self):
        features, decision = self.item("one")
        saved = db.save_decision(features, decision)
        self.assertEqual(saved, {"transaction_id": "one", "anomaly_score": 0.75,
                                 "alert": True, "model_version": "model-1"})
        audit = db.get_decision("one")
        for key, value in saved.items():
            self.assertEqual(audit[key], value)
        self.assertTrue(audit["scored_at"])
        self.assertIsNone(db.get_decision("missing"))

    def test_repeated_id_returns_original_and_changed_features_conflict(self):
        features, decision = self.item("one")
        original = db.save_decision(features, decision)
        _, changed_decision = self.item("one", score=0.1, alert=False)
        self.assertEqual(db.save_decision(features, changed_decision), original)
        changed_features, _ = self.item("one", amount=99)
        self.assertIsNone(db.save_decision(changed_features, decision))
        self.assertEqual(db.get_decision("one")["anomaly_score"], 0.75)

    def test_batch_conflict_rolls_back_new_decisions(self):
        db.save_decision(*self.item("existing"))
        result = db.save_decisions([self.item("new"), self.item("existing", amount=99)])
        self.assertIsNone(result)
        self.assertIsNone(db.get_decision("new"))
        self.assertIsNotNone(db.get_decision("existing"))

    def test_audit_filter_and_pagination(self):
        db.save_decisions([self.item("a"), self.item("b", alert=False), self.item("c")])
        alerts = db.list_decisions(True, None, None, 10, 0)
        self.assertEqual({row["transaction_id"] for row in alerts}, {"a", "c"})
        self.assertTrue(all(row["alert"] for row in alerts))
        all_rows = db.list_decisions(None, None, None, 10, 0)
        page = db.list_decisions(None, None, None, 1, 1)
        self.assertEqual(page, all_rows[1:2])
        self.assertEqual(db.list_decisions(None, "9999-01-01", None, 10, 0), [])

    def test_rules_are_versioned_and_latest_is_active(self):
        self.assertEqual(db.get_active_rules(), (None, None))
        first = db.save_rules(100)
        second = db.save_rules(None)
        self.assertGreater(second["rule_version"], first["rule_version"])
        self.assertEqual(db.get_active_rules(), (second["rule_version"], None))

    def test_currently_saved_rule_version_is_null(self):
        db.save_decision(*self.item("one"))
        row = db.list_decisions(None, None, None, 10, 0)[0]
        self.assertIsNone(row["rule_version"])


if __name__ == "__main__":
    unittest.main()

