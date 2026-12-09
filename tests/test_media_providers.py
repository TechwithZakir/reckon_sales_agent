import base64
import unittest
from types import SimpleNamespace as NS

from reckon_sales_agent.contracts.errors import (
    ProviderRejected,
    ProviderUnavailable,
    Timeout,
    ValidationFailed,
)
from reckon_sales_agent.media.quality import sniff
from reckon_sales_agent.providers.media.base import translate_sdk_error
from reckon_sales_agent.providers.media.factory import build_image_provider
from reckon_sales_agent.providers.media.fake import FAKE_SIZES, FakeImageProvider, make_png
from reckon_sales_agent.providers.media.image_gemini import GeminiImageProvider
from reckon_sales_agent.providers.media.image_openai import OpenAIImageProvider
from reckon_sales_agent.providers.media.registry import SEED_MODELS

PNG = make_png(8, 8, (1, 2, 3))
KEY = "sk-test-SECRET-1234567890"


class RateLimitError(Exception):             # same class names and attributes as the SDKs' errors
    status_code = 429


class InternalServerError(Exception):
    status_code = 503


class BadRequestError(Exception):
    status_code = 400


class AuthenticationError(Exception):
    status_code = 401


class APITimeoutError(Exception):
    pass


class APIConnectionError(Exception):
    pass


class ClientError(Exception):                # google.genai.errors.ClientError carries .code
    def __init__(self, code, text=""):
        super().__init__(text)
        self.code = code


class FakeImages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def generate(self, **kw):
        self.calls.append(("generate", kw))
        if self.error:
            raise self.error
        return self.response

    def edit(self, **kw):
        self.calls.append(("edit", kw))
        if self.error:
            raise self.error
        return self.response


def openai_response(data=PNG, usage=True):
    item = NS(b64_json=base64.b64encode(data).decode() if data is not None else None, revised_prompt=None, url=None)
    return NS(data=[item], usage=NS(input_tokens=12, output_tokens=34, total_tokens=46) if usage else None)


class FakeProviderTests(unittest.TestCase):
    def test_png_is_valid_and_sized_per_aspect(self):
        provider = FakeImageProvider()
        for aspect, (w, h) in FAKE_SIZES.items():
            result = provider.generate("a bakery", aspect, [])
            self.assertEqual(sniff(result.data), ("image/png", w, h))
        self.assertEqual(provider.generate("x1y", "1:1", []).data, provider.generate("x1y", "1:1", []).data)
        self.assertNotEqual(provider.generate("aaa", "1:1", []).data, provider.generate("bbb", "1:1", []).data)

    def test_validates_inputs(self):
        provider = FakeImageProvider()
        for args in (("", "1:1", []), ("ok", "7:3", []), ("ok", "1:1", [b"x"] * 5), ("x" * 4001, "1:1", [])):
            with self.assertRaises(ValidationFailed):
                provider.generate(*args)

    def test_scripted_failure_and_estimate(self):
        provider = FakeImageProvider(price=0.5, fail_with=[Timeout("slow")])
        with self.assertRaises(Timeout):
            provider.generate("abc", "1:1", [])
        self.assertEqual(provider.estimate_cost("1:1").amount, 0.5)


class OpenAIAdapterTests(unittest.TestCase):
    def provider(self, **kw):
        images = FakeImages(**kw)
        return OpenAIImageProvider(KEY, client=NS(images=images)), images

    def test_generate_maps_response_shape(self):
        provider, images = self.provider(response=openai_response())
        result = provider.generate("a bakery window", "4:5", [])
        self.assertEqual((result.data, result.mime_type, result.usage.input_tokens, result.usage.output_tokens),
                         (PNG, "image/png", 12, 34))
        kind, kw = images.calls[0]
        self.assertEqual((kind, kw["size"], kw["n"], kw["output_format"]), ("generate", "1024x1536", 1, "png"))
        self.assertGreater(kw["timeout"], 0)

    def test_references_use_edit_with_files(self):
        provider, images = self.provider(response=openai_response())
        provider.generate("same style", "1:1", [PNG, PNG])
        kind, kw = images.calls[0]
        self.assertEqual((kind, len(kw["image"])), ("edit", 2))
        self.assertEqual(kw["image"][0][1], PNG)

    def test_missing_usage_and_missing_image(self):
        provider, _ = self.provider(response=openai_response(usage=False))
        self.assertEqual(provider.generate("abc", "1:1", []).usage.input_tokens, 0)
        provider, _ = self.provider(response=openai_response(data=None))
        with self.assertRaises(ProviderUnavailable):
            provider.generate("abc", "1:1", [])
        provider, _ = self.provider(response=NS(data=None, usage=None))
        with self.assertRaises(ProviderUnavailable):
            provider.generate("abc", "1:1", [])

    def test_invalid_base64_is_unavailable_not_a_crash(self):
        provider, _ = self.provider(response=NS(data=[NS(b64_json="***not-base64***")], usage=None))
        with self.assertRaises(ProviderUnavailable):
            provider.generate("abc", "1:1", [])

    def test_error_mapping(self):
        cases = [(RateLimitError(KEY), ProviderUnavailable), (InternalServerError(KEY), ProviderUnavailable),
                 (APITimeoutError(KEY), Timeout), (APIConnectionError(KEY), ProviderUnavailable),
                 (BadRequestError(KEY), ProviderRejected), (AuthenticationError(KEY), ProviderRejected)]
        for error, expected in cases:
            provider, _ = self.provider(error=error)
            with self.assertRaises(expected) as ctx:
                provider.generate("abc", "1:1", [])
            self.assertNotIn("SECRET", ctx.exception.detail)
            self.assertNotIn("SECRET", ctx.exception.message_for_user)
            self.assertNotIn("SECRET", repr(ctx.exception))
        provider, _ = self.provider(error=AuthenticationError("x"))
        with self.assertRaises(ProviderRejected) as ctx:
            provider.generate("abc", "1:1", [])
        self.assertEqual(ctx.exception.code, "provider_auth")

    def test_key_never_in_repr_and_missing_key_is_a_setup_error(self):
        self.assertNotIn("SECRET", repr(OpenAIImageProvider(KEY)))
        with self.assertRaises(ProviderRejected) as ctx:
            OpenAIImageProvider("").generate("abc", "1:1", [])
        self.assertEqual(ctx.exception.code, "provider_auth")

    def test_estimate(self):
        self.assertEqual(OpenAIImageProvider(KEY, price_per_image=0.07).estimate_cost("1:1").amount, 0.07)


def gemini_response(data=PNG, mime="image/png", block=None, parts=True):
    part = NS(inline_data=NS(data=data, mime_type=mime), text=None)
    candidate = NS(content=NS(parts=[part] if parts else None))
    return NS(candidates=[candidate], prompt_feedback=NS(block_reason=block) if block else None,
              usage_metadata=NS(prompt_token_count=5, candidates_token_count=1290))


class GeminiModels:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def generate_content(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        return self.response


class GeminiAdapterTests(unittest.TestCase):
    def provider(self, **kw):
        models = GeminiModels(**kw)
        return GeminiImageProvider(KEY, client=NS(models=models)), models

    def test_generate_reads_inline_data(self):
        provider, models = self.provider(response=gemini_response())
        result = provider.generate("a bakery window", "1.91:1", [PNG])
        self.assertEqual((result.data, result.mime_type, result.usage.input_tokens, result.usage.output_tokens),
                         (PNG, "image/png", 5, 1290))
        call = models.calls[0]
        self.assertEqual(call["model"], "gemini-2.5-flash-image")
        self.assertEqual(call["contents"][0], "a bakery window")
        self.assertEqual(len(call["contents"]), 2)
        self.assertEqual(call["config"].image_config.aspect_ratio, "16:9")        # nearest supported ratio

    def test_blocked_prompt_empty_and_text_only_answers_are_rejected(self):
        for response in (gemini_response(block="SAFETY"), gemini_response(parts=False),
                         NS(candidates=None, prompt_feedback=None, usage_metadata=None),
                         NS(candidates=[NS(content=None)], prompt_feedback=None, usage_metadata=None),
                         NS(candidates=[NS(content=NS(parts=[NS(inline_data=None, text="sorry")]))],
                            prompt_feedback=None, usage_metadata=None)):
            provider, _ = self.provider(response=response)
            with self.assertRaises(ProviderRejected):
                provider.generate("abc", "1:1", [])

    def test_unsupported_mime_is_unavailable(self):
        provider, _ = self.provider(response=gemini_response(mime="application/x-evil"))
        with self.assertRaises(ProviderUnavailable):
            provider.generate("abc", "1:1", [])

    def test_error_mapping_uses_code(self):
        for code, expected in ((429, ProviderUnavailable), (500, ProviderUnavailable), (503, ProviderUnavailable),
                               (400, ProviderRejected), (403, ProviderRejected), (408, Timeout)):
            provider, _ = self.provider(error=ClientError(code, KEY))
            with self.assertRaises(expected) as ctx:
                provider.generate("abc", "1:1", [])
            self.assertNotIn("SECRET", ctx.exception.detail + ctx.exception.message_for_user)
        provider, _ = self.provider(error=APITimeoutError("ReadTimeout"))
        with self.assertRaises(Timeout):
            provider.generate("abc", "1:1", [])

    def test_key_not_in_repr(self):
        self.assertNotIn("SECRET", repr(GeminiImageProvider(KEY)))


class FactoryAndTranslateTests(unittest.TestCase):
    def test_factory_reads_the_right_config_key_and_never_logs_it(self):
        asked = []
        entries = {e.spec.provider: e for e in SEED_MODELS}
        openai = build_image_provider(entries["openai"], lambda k: asked.append(k) or "k1")
        gemini = build_image_provider(entries["gemini"], lambda k: asked.append(k) or "k2")
        self.assertEqual(asked, ["rsa_openai_api_key", "rsa_gemini_api_key"])
        self.assertEqual((openai.provider, gemini.provider), ("openai", "gemini"))
        self.assertEqual(build_image_provider(entries["fake"], lambda k: "").provider, "fake")

    def test_translate_passes_typed_errors_through(self):
        err = Timeout("x")
        self.assertIs(translate_sdk_error(err), err)

    def test_unknown_exception_without_status_is_rejected_not_retried(self):
        self.assertIsInstance(translate_sdk_error(ValueError("boom")), ProviderRejected)


class SdkShapeTests(unittest.TestCase):
    """If the real SDKs are installed, the fields the adapters read must exist. Skipped when they are not."""

    def test_openai_response_fields(self):
        try:
            from openai.types import ImagesResponse
            from openai.types.images_response import Usage
        except ImportError:
            self.skipTest("openai not installed")
        self.assertTrue({"data", "usage"} <= set(ImagesResponse.model_fields))
        self.assertTrue({"input_tokens", "output_tokens"} <= set(Usage.model_fields))

    def test_gemini_response_fields(self):
        try:
            from google.genai import types
        except ImportError:
            self.skipTest("google-genai not installed")
        self.assertTrue({"candidates", "prompt_feedback", "usage_metadata"} <= set(types.GenerateContentResponse.model_fields))
        self.assertTrue({"data", "mime_type"} <= set(types.Blob.model_fields))
        self.assertTrue({"prompt_token_count", "candidates_token_count"} <= set(types.GenerateContentResponseUsageMetadata.model_fields))
        self.assertIn("aspect_ratio", types.ImageConfig.model_fields)


if __name__ == "__main__":
    unittest.main()
