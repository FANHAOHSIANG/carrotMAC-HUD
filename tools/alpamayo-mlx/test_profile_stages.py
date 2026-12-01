import unittest
from profile_stages import summarize_stages
class TestProfileSummary(unittest.TestCase):
    def test_nested(self):
        self.assertEqual(summarize_stages({"decode_plus_expert":[100,20],"expert":[30,10]})["decode_excluding_expert_estimate"],80)
    def test_empty(self):
        self.assertEqual(summarize_stages({}),{})
