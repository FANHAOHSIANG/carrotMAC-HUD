import unittest
from hud_material import material_ops,PROFILES

class TestMaterial(unittest.TestCase):
    def test_profiles_distinct_and_bounded(self):
        self.assertEqual(len(PROFILES),10)
        ops=[material_ops(x,"instrument") for x in PROFILES]
        self.assertEqual(len(set(ops)),10)
        self.assertEqual(material_ops("original","instrument"),())
        for theme in PROFILES:
            for role in ("instrument","route"):
                lines=material_ops(theme,role)
                self.assertLessEqual(len(lines),15)
                for op in lines:
                    if op[0]=="line":
                        _,a,b,c,d,w,alpha=op
                        self.assertTrue(all(0<=v<=1 for v in (a,b,c,d)))
                        self.assertLessEqual(w,2)
                    else:
                        _,a,b,c,d,alpha=op
                        self.assertTrue(0<=a<=a+c<=1 and 0<=b<=b+d<=1)
                    self.assertTrue(0<=alpha<=185)
