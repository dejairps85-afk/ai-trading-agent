import unittest
import random
from futures_lab.sbe_level_index import LevelIndex
from futures_lab.sbe_superdom_features import _levels
from futures_lab.umdf_order_book import Order

class LevelIndexTests(unittest.TestCase):
    def test_random_updates_match_full_rebuild(self):
        rng=random.Random(17)
        orders={1:Order(1,"buy",100,20),2:Order(2,"sell",110,20)}
        idx=LevelIndex(orders.values())
        for k in range(3,303):
            side=rng.choice(("buy","sell"))
            price=rng.randrange(90,101) if side=="buy" else rng.randrange(110,121)
            new=Order(k,side,price,rng.randrange(1,501))
            idx.replace(None,new);orders[k]=new
            if k%3==0:
                oid=rng.choice(list(orders)[2:])
                prev=orders[oid]
                new=Order(oid,prev.side,prev.ticks,prev.quantity+1)
                idx.replace(prev,new);orders[oid]=new
            if k%5==0:
                oid=rng.choice(list(orders)[2:])
                idx.replace(orders.pop(oid),None)
            self.assertEqual(idx.levels(),_levels(orders.values(),5))
        self.assertTrue(idx.verify(orders.values()))

    def test_reprice_and_removal(self):
        a,b=Order(1,"buy",100,250),Order(2,"sell",102,10)
        idx=LevelIndex([a,b])
        n=Order(1,"buy",99,500)
        idx.replace(a,n)
        self.assertEqual(idx.levels()[0],((99,500),))
        idx.replace(n,None)
        with self.assertRaises(ValueError):idx.levels()

    def test_invalid_transition_fails_closed(self):
        a=Order(1,"buy",100,250)
        idx=LevelIndex([a])
        with self.assertRaises(ValueError):idx.replace(None,a)
        with self.assertRaises(ValueError):idx.verify([a])
