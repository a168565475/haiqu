"""DeepSeek 按格式写（M11 试做）：格式要求怎么给、回来怎么核对、不对怎么再要一次。全部用假数据，不连网。"""
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.ai_gateway.llm.base import LLMError, LLMFile, LLMRequest
from apps.ai_gateway.llm.json_format import example, schema_problems

from .test_deepseek import OPEN, USAGE, Wire, client
from .test_openai import http_error

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["label", "notes"], "properties": {
    "label": {"type": "string", "enum": ["YES", "NO"]},
    "notes": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["step"], "properties": {"step": {"type": "integer"}}}}}}
GOOD = '{"label": "YES", "notes": [{"step": 1}]}'


def body(content, finish="stop"):
    return {"id": "r1", "model": "deepseek-flash", "choices": [{"finish_reason": finish, "message": {"content": content}}], "usage": USAGE}


def request(**more):
    return LLMRequest(**{"task": "outreach.letter_check", "system": "原来的提示词 {不动}", "user": "信", "schema": SCHEMA, "prompt_version": "v1", "max_tokens": 800, **more})


class FormatTests(SimpleTestCase):
    def test_every_way_of_being_wrong_is_named(self):
        for value, problem in (({"label": "YES"}, "answer.notes is missing"), ({"label": "MAYBE", "notes": []}, "answer.label must be one of: YES, NO"),
                               ({"label": "YES", "notes": [], "more": 1}, "answer.more is not allowed"), ({"label": "YES", "notes": "无"}, "answer.notes must be of type array"),
                               ({"label": "YES", "notes": [{"step": "1"}]}, "answer.notes[0].step must be of type integer"),
                               ({"label": "YES", "notes": [{"step": True}]}, "answer.notes[0].step must be of type integer"), ([], "answer must be of type object")):
            with self.subTest(problem):
                self.assertEqual(schema_problems(SCHEMA, value), [problem])
        self.assertEqual(schema_problems(SCHEMA, {"label": "NO", "notes": [{"step": 2}]}), [])

    def test_the_shape_shown_to_the_model_fits_the_schema(self):
        self.assertEqual(schema_problems(SCHEMA, example(SCHEMA)), [])


class CompleteJsonTests(SimpleTestCase):
    def ask(self, *answers, **more):
        self.wire = Wire(*answers)
        with patch(OPEN, self.wire):
            return client(reasoning_effort="low").complete_json(request(**more))

    def test_request_keeps_our_prompt_and_adds_the_format(self):
        response = self.ask(body(GOOD))
        payload = self.wire.payload()
        self.assertEqual((payload["response_format"], payload["stream"], payload["reasoning_effort"], payload["max_tokens"]), ({"type": "json_object"}, False, "low", 4800))
        system, user = payload["messages"]
        self.assertTrue(system["content"].startswith("原来的提示词 {不动}\n\nOUTPUT FORMAT"))
        self.assertIn('"enum": ["YES", "NO"]', system["content"])
        self.assertEqual(user, {"role": "user", "content": "信"})
        self.assertEqual((response.data, response.raw["format_retries"]), ({"label": "YES", "notes": [{"step": 1}]}, 0))
        self.assertEqual((response.input_tokens, response.output_tokens, response.cached_tokens), (900, 40, 512))

    def test_a_wrong_answer_is_asked_once_more_with_what_is_wrong(self):
        response = self.ask(body('{"label": "MAYBE", "notes": []}'), body(GOOD))
        again = self.wire.payload(1)["messages"]
        self.assertEqual([row["role"] for row in again], ["system", "user", "assistant", "user"])
        self.assertIn("answer.label must be one of: YES, NO", again[-1]["content"])
        self.assertEqual((response.raw["format_retries"], response.input_tokens, response.output_tokens), (1, 1800, 80))  # 两次都算钱

    def test_a_blank_answer_is_asked_again_as_it_was(self):
        """官方写明有时会回一串空格。"""
        response = self.ask(body("   \n "), body(GOOD))
        self.assertEqual(self.wire.payload(1)["messages"], self.wire.payload(0)["messages"])
        self.assertEqual((response.raw["format_retries"], response.raw["blank_answers"]), (1, 1))

    def test_twice_wrong_stops(self):
        for bad, code, blank in (("{}", "SCHEMA_MISMATCH", 0), ("好的，如下", "BAD_RESPONSE", 0), ("", "BAD_RESPONSE", 2)):
            with self.subTest(bad), self.assertRaises(LLMError) as caught:
                self.ask(body(bad), body(bad))
            self.assertEqual((caught.exception.code, caught.exception.blank_answers, len(self.wire.requests)), (code, blank, 2))

    def test_cut_off_refused_and_out_of_money_are_not_asked_again(self):
        for answer, code in ((body('{"label"', "length"), "TRUNCATED"), (body("", "content_filter"), "REFUSED"), (http_error(402), "QUOTA_EXCEEDED"), (http_error(401), "AUTH_FAILED")):
            with self.subTest(code), self.assertRaises(LLMError) as caught:
                self.ask(answer)
            self.assertEqual((caught.exception.code, len(self.wire.requests)), (code, 1))

    def test_a_busy_server_is_tried_again(self):
        self.assertEqual(self.ask(http_error(503), body(GOOD)).raw["format_retries"], 0)

    def test_files_are_refused(self):
        with self.assertRaises(LLMError) as caught:
            self.ask(files=(LLMFile("a.pdf", "application/pdf", b"x"),))
        self.assertEqual((caught.exception.code, self.wire.requests), ("FILES_UNSUPPORTED", []))
