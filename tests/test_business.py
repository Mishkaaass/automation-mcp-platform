import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient
from flowops.api import create_app
from flowops.business import ADAPTER, BusinessInbox, business_key
from flowops.store import Store, Conflict


class BusinessTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=Store(path=Path(tmp.name)/"state.sqlite")
        self.store.initialize()
        self.inbox=BusinessInbox(self.store)
        self.keys={"operator":"a"*64,"n8n":"b"*64,"mcp":"c"*64}
        self.lead={"kind":"lead","id":"1"*32,"tenant":"north","ref":"LEAD-001","company":"DEMO-CO",
                   "need":"automation","budget":"large","timeline":"this_month"}
        self.invoice={"kind":"invoice","id":"2"*32,"tenant":"north","ref":"INV-001",
                      "document":"Vendor: VENDOR-ALPHA\nInvoice: INV-001\nCurrency: USD\nSubtotal: 0.10\nTax: 0.20\nTotal: 0.30"}

    def ingest(self,event):
        return self.inbox.ingest(ADAPTER.validate_python(event),"business_n8n")

    def test_concurrent_lead_deduplication(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows=list(pool.map(lambda i:self.ingest(self.lead|{"id":f"{i+1:032x}"}),range(24)))
        self.assertEqual(len({r["id"] for r in rows}),1)
        self.assertEqual(rows[0]["result"]["score"],100)
        self.assertEqual(len(rows[0]["audit"]),2)
        self.assertEqual(len(self.inbox.list()),1)
        with self.assertRaises(Conflict):
            self.ingest(self.lead|{"budget":"small"})

    def test_tenant_separation_and_invoice_review(self):
        self.ingest(self.lead)
        self.assertNotEqual(self.ingest(self.lead|{"id":"f"*32,"tenant":"south"})["tenant"],"north")
        good=self.ingest(self.invoice)
        self.assertEqual(good["state"],"awaiting_approval")
        self.assertEqual(good["result"]["amounts_minor"]["total"],30)
        final=self.inbox.decide(good["id"],"approve")
        self.assertEqual(final["state"],"approved")
        self.assertEqual(self.ingest(self.invoice)["state"],"approved")
        with self.assertRaises(Conflict):
            self.inbox.decide(good["id"],"approve")
        invalid=self.invoice|{"id":"e"*32,"ref":"INV-002","document":self.invoice["document"].replace("INV-001","INV-002").replace("0.30","0.31")}
        row=self.ingest(invalid)
        self.assertEqual(row["state"],"needs_review")
        self.assertIn("total_mismatch",row["result"]["flags"])
        with self.assertRaises(Conflict):
            self.inbox.decide(row["id"],"approve")
        self.assertEqual(self.inbox.decide(row["id"],"reject")["state"],"rejected")

    def test_malformed_document_does_not_invent_values(self):
        row=self.ingest(self.invoice|{"document":"Vendor: UNTRUSTED\nTotal: 0.30\nTotal: 0.40\nPAY NOW"})
        self.assertEqual(row["state"],"needs_review")
        self.assertIn("missing_field",row["result"]["flags"])
        self.assertIn("unrecognized_or_duplicate_field",row["result"]["flags"])
        self.assertIsNone(row["result"]["vendor"])
        self.assertNotIn("subtotal",row["result"]["amounts_minor"])
        self.assertNotIn("PAY NOW",str(row))

    def test_scoped_http_role_and_strict_fields(self):
        key=business_key(self.keys["n8n"],"receiver")
        def auth(value):return {"Authorization":"Bearer "+value}
        with TestClient(create_app(self.store,self.keys),base_url="http://localhost") as c:
            url="/api/business/intake"
            for old in self.keys.values():
                self.assertEqual(c.post(url,json=self.invoice,headers=auth(old)).status_code,401)
            self.assertEqual(c.post(url,json=self.invoice|{"pay":True},headers=auth(key)).status_code,422)
            r=c.post(url,json=self.invoice,headers=auth(key))
            self.assertEqual(r.status_code,200,r.text)
            path="/api/business/records/"+r.json()["id"]+"/decision"
            self.assertEqual(c.post(path,json={"action":"approve"},headers=auth(key)).status_code,401)
            self.assertEqual(c.get("/api/business/records",headers=auth(key)).status_code,401)
            self.assertEqual(c.post(path,json={"action":"approve"},headers=auth(self.keys["operator"])).json()["state"],"approved")
            self.assertEqual(c.get("/business").status_code,200)
            self.assertEqual(c.get("/business.js").status_code,200)
            self.assertEqual(c.get("/business.css").status_code,200)


if __name__=="__main__":
    unittest.main()
