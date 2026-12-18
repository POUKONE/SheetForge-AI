from io import BytesIO
from backend.tests import test_apps
from demo_v6 import create_demo


class Dashboard(test_apps.TestCase):
    setUp = test_apps.Apps.setUp
    generate = test_apps.Apps.generate
    rows = test_apps.Apps.rows
    write = test_apps.Apps.write

    def energy(self):
        buf=BytesIO()
        create_demo(buf)
        self.book=buf.getvalue()
        self.plan["modules"][0]["fields"]=["Code_Site","Region"]
        self.plan["modules"][1].update(sheet="Releves",fields=["Site_ID","Date","Energie","Temperature","Alerte"])
        self.generate()

    def test_energy(self):
        self.energy()
        out=self.rows()
        d=out["dashboard"]
        self.assertEqual((out["value"],d["distinct"],d["average"]),(110,2,18.25))
        self.assertEqual(d["matches"],1)
        self.assertEqual(d["breakdown"][0]["values"],[50,20])
        self.assertEqual([x["value"] for x in d["series"]],[80,30])
        self.assertEqual([x["count"] for x in d["distribution"]],[3,1])
        self.assertEqual(self.rows(category="Dans la limite")["value"],60)
        self.assertEqual(self.rows(period="2026-02",q="A01")["value"],20)
        self.assertEqual(self.rows(sort=2,descending=True)["rows"][0]["values"][2],50)
        self.assertEqual(self.rows(q="absent")["dashboard"]["series"],[])
        row=self.rows(period="2026-02",q="A01")["rows"][0]
        self.write(id=row["id"],action="edit",values=["A01","2026-02","35","15",""])
        self.assertEqual(self.rows()["value"],125)
        self.assertEqual(self.rows(category="Au-dessus")["total"],2)

    def test_limits(self):
        self.generate()
        self.assertEqual(self.rows(0)["dashboard"]["series"],[])
        for params in ({"sort":88},{"period":"2026-02"}):
            self.assertEqual(self.c.get(self.url+"rows",params={"index":0,**params}).status_code,422)

    def test_dates(self):
        from backend.app.services.dashboard import month_key
        self.assertEqual(month_key("01/12/2026"),"2026-12")
        self.assertIsNone(month_key("31/02/2026"))

    def test_population(self):
        self.book=test_apps.make_book({"Dossiers":[["Service","Delai"]]+[[f"S{i%9}",i] for i in range(10000)]})
        self.plan["modules"]=[dict(sheet="Dossiers",title="Délais",fields=["Service","Delai"],agg="mean",measure="Delai",group="Service")]
        self.generate()
        r=self.rows(0,page=399)
        self.assertEqual((len(r["rows"]),r["value"]),(25,4999.5))
        self.assertEqual(sum(x["count"] for x in r["dashboard"]["distribution"]),10000)
