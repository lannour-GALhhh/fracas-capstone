"""Tests for the Overpass fetch/failover layer. HTTP is mocked; no network."""

from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from barangays.importers import streets

HTML_ERROR = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<html><body>'
    '<p><strong style="color:#FF0000">Error</strong>: runtime error: Query timed out in "query" at line 1 after 181 seconds.</p>'
    "</body></html>"
)


def _response(status=200, json_data=None, text=""):
    response = MagicMock(status_code=status, text=text)
    response.raise_for_status.return_value = None
    if json_data is None:
        response.json.side_effect = ValueError("not json")
    else:
        response.json.return_value = json_data
    return response


@patch("barangays.importers.streets.time.sleep")
class OverpassFailoverTests(SimpleTestCase):
    def test_html_error_page_fails_over_to_next_mirror(self, _sleep):
        ok = _response(json_data={"elements": [{"id": 1}]})
        with patch("barangays.importers.streets.requests.post", side_effect=[_response(text=HTML_ERROR), ok]) as post:
            elements = streets.fetch_named_ways(6.9, 122.0, 7.0, 122.1)
        self.assertEqual(elements, [{"id": 1}])
        self.assertEqual(post.call_count, 2)
        self.assertNotEqual(post.call_args_list[0].args[0], post.call_args_list[1].args[0])

    def test_all_mirrors_non_json_raises_readable_error(self, _sleep):
        with patch("barangays.importers.streets.requests.post", return_value=_response(text=HTML_ERROR)):
            with self.assertRaises(streets.StreetDetectionError) as ctx:
                streets.fetch_named_ways(6.9, 122.0, 7.0, 122.1)
        message = str(ctx.exception)
        self.assertIn("runtime error: Query timed out", message)
        self.assertNotIn("<", message)

    def test_retry_status_fails_over(self, _sleep):
        ok = _response(json_data={"elements": []})
        with patch("barangays.importers.streets.requests.post", side_effect=[_response(status=429), ok]):
            self.assertEqual(streets.fetch_named_ways(6.9, 122.0, 7.0, 122.1), [])

    def test_remark_without_elements_raises(self, _sleep):
        bad = _response(json_data={"elements": [], "remark": "runtime error: out of memory"})
        with patch("barangays.importers.streets.requests.post", return_value=bad):
            with self.assertRaisesMessage(streets.StreetDetectionError, "out of memory"):
                streets.fetch_named_ways(6.9, 122.0, 7.0, 122.1)
