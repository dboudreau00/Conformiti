"""0.9.5om review, phase B: the framework list costs the same few queries however many frameworks there are.

Each row counted its controls and its implemented controls with a query apiece, and each nested category its controls
with another: 41 queries for the four built-in libraries, on every load of the Controls page. The counts now come from
the list's own queries, in the same order as before."""
from django.db import connection
from django.test.utils import CaptureQueriesContext

from compliance.models import Control, ControlCategory, Framework
from testutils import APITestBase


def add_framework(key, name, categories=3, controls=2):
    """A framework with ``categories`` categories of ``controls`` controls each, the first of each implemented."""
    framework = Framework.objects.create(key=key, name=name, version="1")
    for c in range(categories):
        category = ControlCategory.objects.create(framework=framework, key=f"{key}{c}", name=f"{name} {c}",
                                                  order=categories - c)
        for n in range(controls):
            Control.objects.create(category=category, control_id=f"{key}{c}.{n}", title="x",
                                   status=Control.Status.IMPLEMENTED if n == 0 else Control.Status.NOT_STARTED)
    return framework


class FrameworkListTests(APITestBase):
    def listed(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client_for(self.manager).get("/api/frameworks/")
        self.assertEqual(response.status_code, 200, response.content)
        return response.data["results"], len(queries.captured_queries)

    def test_more_frameworks_and_categories_cost_no_more_queries(self):
        _, before = self.listed()
        add_framework("aaa", "Alpha")
        add_framework("bbb", "Beta")
        rows, after = self.listed()
        self.assertEqual(after, before)
        self.assertEqual([r["name"] for r in rows], ["Alpha", "Beta", "Test Framework"])

    def test_the_counts_and_the_order_are_as_before(self):
        add_framework("aaa", "Alpha", categories=2, controls=3)
        Control.objects.filter(pk=self.tree.c1.pk).update(status=Control.Status.IMPLEMENTED)
        rows = {r["key"]: r for r in self.listed()[0]}
        self.assertEqual((rows["aaa"]["control_count"], rows["aaa"]["implemented_count"]), (6, 2))
        self.assertEqual((rows["tfw"]["control_count"], rows["tfw"]["implemented_count"]), (2, 1))
        # Categories in their own order (order, then key), each with its own count.
        self.assertEqual([(c["key"], c["control_count"]) for c in rows["aaa"]["categories"]],
                         [("aaa1", 3), ("aaa0", 3)])
        empty = Framework.objects.create(key="zzz", name="Zeta")
        ControlCategory.objects.create(framework=empty, key="Z", name="Z", order=0)
        rows = {r["key"]: r for r in self.listed()[0]}
        self.assertEqual((rows["zzz"]["control_count"], rows["zzz"]["implemented_count"]), (0, 0))
        self.assertEqual(rows["zzz"]["categories"][0]["control_count"], 0)

    def test_one_framework_and_a_new_one_still_count(self):
        response = self.client_for(self.manager).get("/api/frameworks/tfw/")
        self.assertEqual((response.data["control_count"], response.data["categories"][0]["control_count"]), (2, 2))
        made = self.client_for(self.admin).post("/api/frameworks/", {"key": "new", "name": "New"}, format="json")
        self.assertEqual(made.status_code, 201, made.content)
        self.assertEqual((made.data["control_count"], made.data["implemented_count"]), (0, 0))


class FrameworkOrderingTests(APITestBase):
    """Fix round: ?ordering= takes only the framework's own columns. Ordering by its categories joined them and split
    each framework into a row per category, each with part of the counts."""

    def test_a_relation_cannot_be_sorted_on(self):
        add_framework("aaa", "Alpha", categories=2, controls=2)
        response = self.client_for(self.manager).get("/api/frameworks/?ordering=categories")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([(r["key"], r["control_count"]) for r in response.data["results"]], [("aaa", 4), ("tfw", 2)])

    def test_the_frameworks_own_columns_still_sort(self):
        Framework.objects.create(key="aaa", name="Zulu", version="1")
        api = self.client_for(self.manager)
        self.assertEqual([r["key"] for r in api.get("/api/frameworks/?ordering=key").data["results"]], ["aaa", "tfw"])
        self.assertEqual([r["key"] for r in api.get("/api/frameworks/?ordering=-name").data["results"]],
                         ["aaa", "tfw"])
