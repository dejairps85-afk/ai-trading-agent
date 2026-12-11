import unittest
from types import SimpleNamespace
from futures_lab.research_forest import fit_forest

class ConstantColumnTests(unittest.TestCase):
    def test_constant_padding_does_not_dilute_candidate_selection(self):
        train=[SimpleNamespace(inputs=(0,0,0,0,0,0,0,y),target=y)
               for y in (-1,1)*20]
        model=fit_forest(train,trees=15,features=1)
        for y in (-1,1):
            self.assertEqual(model.predict((0,0,0,0,0,0,0,y)),y)
        for tree in model.trees:
            if isinstance(tree,tuple):
                self.assertEqual(tree[0],7)
