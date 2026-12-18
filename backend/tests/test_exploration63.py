from unittest.mock import patch
from backend.tests import test_apps, test_dashboard62
from backend.app.services.exploration import Reading


class Analytics(test_apps.TestCase):
    setUp=test_apps.Apps.setUp
    generate=test_apps.Apps.generate
    energy=test_dashboard62.Dashboard.energy
    rows=test_apps.Apps.rows

    def request(self,status=200,**opts):
        body=dict(index=1,version=1,measure="Energie",group="Site_ID",other="Temperature",date="Date",agg="sum")
        body.update(opts)
        r=self.c.post(self.url+"explore",json=body)
        self.assertEqual(status,r.status_code,r.text[:300])
        return r.json()

    def test_energy(self):
        self.energy()
        a=self.request(threshold=30)
        t=a["comparison"]
        self.assertEqual(t["total"]["pct"],-62.5)
        self.assertEqual(t["fastest"]["name"],"B02")
        self.assertEqual([x["share"] for x in t["items"]],[60,40])
        self.assertEqual(a["scenario"]["above"],1)
        self.assertEqual(self.request(threshold=15)["scenario"]["above"],3)
        self.assertEqual(self.rows()["version"],1)
        self.assertIsNone(a["coefficient"])
        self.assertIsNone(a["bounds"])
        self.assertEqual(self.request(category="Dans la limite")["overall"],60)
        self.assertEqual(self.request(q="absent")["n"],0)
        self.assertIsNone(self.request(agg="mean")["comparison"]["items"][0]["share"])
        self.assertEqual(self.request(agg="count")["overall"],4)
        self.request(422,group="non approuvé")
        self.request(422,start="2026-02",end="2026-01")
        self.request(409,version=2)

    def test_model(self):
        self.energy()
        with patch("backend.app.services.exploration.Local.request") as request:
            request.return_value=Reading(priority=1,context=2,question=0)
            self.assertIn("60 %",self.request(explain=True)["selected"]["facts"][1])
            request.return_value=Reading(priority=-1,context=0,question=0)
            self.assertIsNone(self.request(explain=True)["selected"])
            request.return_value=None
            self.assertIsNone(self.request(explain=True)["selected"])

    def test_many(self):
        self.book=test_apps.make_book({"Suivi":[["Service","Delai","Duree"]]+[["S"+str(i%3),i,2*i] for i in range(9998)]+[["S1",1000000,2000000],["S2",None,0]]})
        self.plan["modules"]=[dict(sheet="Suivi",title="Délais",fields=["Service","Delai","Duree"])]
        self.generate()
        a=self.request(index=0,measure="Delai",other="Duree",date="",group="Service")
        self.assertEqual(a["used"],9999)
        self.assertAlmostEqual(a["coefficient"],1)
        self.assertEqual(a["flagCount"],1)
        self.assertIsNone(a["comparison"])
