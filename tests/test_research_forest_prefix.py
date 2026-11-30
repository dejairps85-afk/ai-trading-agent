import unittest
from random import Random
from fractions import Fraction
from futures_lab.research_forest import grow,majority,impurity

def reference(rows,depth,rng,features):
    label=majority(y for _,y in rows)
    if depth==0 or len(rows)<2 or not impurity(rows):
        return label
    best=None
    loss=impurity(rows)
    active=[j for j,col in enumerate(zip(*(x for x,_ in rows))) if len(set(col))>1]
    for j in rng.sample(active,min(features,len(active))):
        values=sorted({x[j] for x,_ in rows})
        for a,b in zip(values,values[1:]):
            cut=(a+b)/2
            left=[r for r in rows if r[0][j]<=cut]
            right=[r for r in rows if r[0][j]>cut]
            score=(len(left)*impurity(left)+len(right)*impurity(right))/len(rows)
            if score<loss:
                loss,best=score,(j,cut,left,right)
    if best is None:
        return label
    j,cut,left,right=best
    return (j,cut,reference(left,depth-1,rng,features),reference(right,depth-1,rng,features))

class ForestPrefixTests(unittest.TestCase):
    def test_exact_tree_parity(self):
        for seed in range(30):
            rng=Random(seed)
            rows=[(tuple(Fraction(rng.randrange(5),3) for _ in range(4)),rng.choice((-1,0,1))) for _ in range(40)]
            self.assertEqual(grow(rows,3,Random(seed),3),reference(rows,3,Random(seed),3))
    def test_constant_features(self):
        self.assertEqual(grow([((Fraction(1),),-1),((Fraction(1),),0)],3,Random(42),1),0)
