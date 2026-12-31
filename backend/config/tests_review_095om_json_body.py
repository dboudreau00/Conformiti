"""0.9.5om review, phase B fix round 2: the JSON parser settles two hostile bodies once, for every view.

A body nested deeper than the interpreter can parse raised RecursionError past DRF's parser, a 500 on any route. A
lone surrogate (JSON spells one as \\ud800) reached the views: a serializer's text field refused it, but a value a view
read by hand, or one in a JSON column, went on to the database, which cannot store it. The parser now answers the
first with a 400 and removes the second, in keys and values at any depth, so the text every check sees is the text
that is stored."""
import json

from django.test import SimpleTestCase
from rest_framework.test import APIClient

from config.parsers import MAX_DEPTH, nested_too_deeply, without_lone_surrogates
from governance.models import Risk
from testutils import APITestBase


def nested(depth):
    return "[" * depth + "]" * depth


class NestedBodyTests(APITestBase):
    def send(self, text, path="/api/risks/"):
        client = APIClient(raise_request_exception=False)
        client.force_authenticate(self.admin)
        return client.generic("POST", path, text, content_type="application/json")

    def test_a_body_nested_past_the_parser_is_a_400(self):
        for body in ('{"title": ' + nested(100000) + "}", nested(100000)):
            with self.subTest(top=body[:1]):
                response = self.send(body)
                self.assertEqual(response.status_code, 400, response.content[:200])
                self.assertEqual(response.json(), {"detail": "The JSON is nested too deeply.", "code": "bad_body"})
        self.assertFalse(Risk.objects.exists())

    def test_a_body_past_the_depth_limit_is_a_400_on_every_python(self):
        # Python 3.14 parses a body thousands of levels deep without a RecursionError, so the limit is the parser's.
        for depth in (MAX_DEPTH + 1, 5000):
            with self.subTest(depth=depth):
                response = self.send('{"title": "Deep", "description": "x", "extra": ' + nested(depth) + "}")
                self.assertEqual(response.status_code, 400, response.content[:200])
                self.assertEqual(response.json(), {"detail": "The JSON is nested too deeply.", "code": "bad_body"})
        self.assertFalse(Risk.objects.exists())

    def test_a_body_at_the_depth_limit_parses(self):
        response = self.send('{"title": "Deep enough", "description": "x", "extra": ' + nested(MAX_DEPTH - 1) + "}")
        self.assertEqual(response.status_code, 201, response.content[:300])

    def test_ordinary_nesting_still_parses(self):
        response = self.send(json.dumps({"title": "Nested notes", "description": "x", "extra": [[[["deep"]]]]}))
        self.assertEqual(response.status_code, 201, response.content[:300])


class LoneSurrogateTests(APITestBase):
    def send(self, method, path, text, user=None):
        client = APIClient(raise_request_exception=False)
        client.force_authenticate(user or self.admin)
        return client.generic(method, path, text, content_type="application/json")

    def test_a_lone_surrogate_in_a_text_field_is_removed_and_the_rest_saved(self):
        response = self.send("POST", "/api/risks/",
                             '{"title": "Stale\\ud800 accounts", "description": "Half an emoji: \\udc00"}')
        self.assertEqual(response.status_code, 201, response.content[:300])
        risk = Risk.objects.get()
        self.assertEqual((risk.title, risk.description), ("Stale accounts", "Half an emoji:"))

    def test_a_real_pair_is_kept(self):
        response = self.send("POST", "/api/risks/", '{"title": "Locked \\ud83d\\udd12 bucket"}')
        self.assertEqual(response.status_code, 201, response.content[:300])
        self.assertEqual(Risk.objects.get().title, "Locked \U0001F512 bucket")


class WalkTests(SimpleTestCase):
    def test_keys_and_values_at_any_depth(self):
        data = {"a\ud800": ["x\udfff", {"k\udc00": "v\ud801", "n": 3, "t": True, "z": None}], "b": "plain"}
        self.assertEqual(without_lone_surrogates(data),
                         {"a": ["x", {"k": "v", "n": 3, "t": True, "z": None}], "b": "plain"})

    def test_deep_lists_are_walked_without_recursion(self):
        data = text = "\ud800end"
        for _ in range(5000):
            data = [data]
        cleaned = without_lone_surrogates(data)
        for _ in range(5000):
            cleaned = cleaned[0]
        self.assertEqual((cleaned, text), ("end", "\ud800end"))


class DepthTests(SimpleTestCase):
    def test_depth_counts_lists_and_objects_alike(self):
        self.assertFalse(nested_too_deeply({"a": [{"b": [1]}]}, limit=4))
        self.assertTrue(nested_too_deeply({"a": [{"b": [1]}]}, limit=3))
        self.assertFalse(nested_too_deeply("text", limit=0))
