"""Small dependency-free research forest using bootstrap and random features."""
from dataclasses import dataclass
from collections import Counter
from random import Random
from fractions import Fraction
from .research_centroid import vector
from .research_baseline import validate_target

def majority(labels):
    counts=Counter(labels)
    return max((0,-1,1),key=lambda c:counts[c])

def impurity(rows):
    n=len(rows)
    return 1-sum(Fraction(c*c,n*n) for c in Counter(y for _,y in rows).values())

def grow(rows,depth,rng,features):
    label=majority(y for _,y in rows)
    if depth==0 or len(rows)<2 or not impurity(rows):
        return label
    best=None
    loss=impurity(rows)
    n=len(rows)
    active=[j for j in range(len(rows[0][0])) if any(x[j]!=rows[0][0][j] for x,_ in rows)]
    for j in rng.sample(active,min(features,len(active))):
        ordered=sorted(rows,key=lambda r:r[0][j])
        left_counts=Counter()
        right_counts=Counter(y for _,y in ordered)
        for k in range(1,n):
            y=ordered[k-1][1]
            left_counts[y]+=1
            right_counts[y]-=1
            a,b=ordered[k-1][0][j],ordered[k][0][j]
            if a==b:
                continue
            score=1-(Fraction(sum(c*c for c in left_counts.values()),k)+Fraction(sum(c*c for c in right_counts.values()),n-k))/n
            if score<loss:
                loss=score
                best=(j,(a+b)/2)
    if best is None:
        return label
    j,cut=best
    left=[r for r in rows if r[0][j]<=cut]
    right=[r for r in rows if r[0][j]>cut]
    return (j,cut,grow(left,depth-1,rng,features),grow(right,depth-1,rng,features))

@dataclass(frozen=True)
class Forest:
    trees: tuple
    def votes(self,inputs):
        x=vector(inputs)
        def vote(node):
            while isinstance(node,tuple):
                j,cut,left,right=node
                node=left if x[j]<=cut else right
            return node
        return tuple(vote(tree) for tree in self.trees)
    def predict(self,inputs):
        return majority(self.votes(inputs))

def fit_forest(train,*,trees=15,max_depth=3,features=3,seed=42):
    if any(type(v) is not int for v in (trees,max_depth,features,seed)) or not 1<=trees<=50 or not 1<=max_depth<=6 or not 1<=features<=8:
        raise ValueError("Invalid forest settings")
    rows=[]
    for s in train:
        if len(rows)>=5000:
            raise ValueError("Experimental sample limit exceeded")
        rows.append((vector(s.inputs),validate_target(s.target)))
    if len({y for _,y in rows})<2:
        raise ValueError("At least two classes required")
    rng=Random(seed)
    return Forest(tuple(grow(rng.choices(rows,k=len(rows)),max_depth,rng,features) for _ in range(trees)))
