import json

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, RateLimitError
from pydantic import ValidationError

from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, validate_llm_config


class LLMError(Exception):
    pass


def generate_json(system_prompt: str, user_prompt: str, response_model, max_output_tokens: int = 1600, max_retries: int = 1):
    validate_llm_config()
    client = OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL, timeout=45.0, max_retries=max_retries)
    try:
        response = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            response_format={"type": "json_object"},
            temperature=0.3,
            max_tokens=max_output_tokens,
        )
        content = response.choices[0].message.content
        if not content:
            raise LLMError("The LLM returned an empty response")
        try:
            payload = json.loads(content)
            return response_model.model_validate(payload)
        except (json.JSONDecodeError, ValidationError) as exc:
            raise LLMError(f"The LLM response was not valid expected JSON: {exc}") from exc
    except RateLimitError as exc:
        raise LLMError("The LLM provider rate limit was reached; try again shortly") from exc
    except APITimeoutError as exc:
        raise LLMError("The LLM provider timed out after 45 seconds") from exc
    except APIConnectionError as exc:
        raise LLMError("Could not connect to the configured LLM provider") from exc
    except APIStatusError as exc:
        raise LLMError(f"The LLM provider returned HTTP {exc.status_code}") from exc
