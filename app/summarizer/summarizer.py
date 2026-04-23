"""AI-powered summarization and content analysis."""

import json
from dataclasses import dataclass
from typing import Optional

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class SummaryResult:
    """Result of summarization."""

    summary: str
    key_points: list[str]
    tactical_relevance: str


class Summarizer:
    """Summarize articles for offensive security context."""

    def __init__(self):
        self.use_local = settings.local_llm_url is not None
        self.use_openai = settings.openai_api_key is not None
        self.local_url = settings.local_llm_url
        self.local_model = settings.local_llm_model
        self.openai_model = settings.openai_model

    async def _call_local_llm(self, prompt: str) -> Optional[str]:
        """Call local Ollama/LM Studio instance."""
        import httpx

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    self.local_url,
                    json={
                        "model": self.local_model,
                        "prompt": prompt,
                        "stream": False,
                        "options": {
                            "temperature": 0.3,
                            "num_predict": 300,
                        },
                    },
                )
                response.raise_for_status()
                data = response.json()
                return data.get("response", "")
        except Exception as e:
            logger.warning(f"Local LLM call failed: {e}")
            return None

    async def _call_openai(self, prompt: str) -> Optional[str]:
        """Call OpenAI API."""
        try:
            import openai

            client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
            response = await client.chat.completions.create(
                model=self.openai_model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an offensive security analyst. Summarize content for red teamers.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=300,
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.warning(f"OpenAI call failed: {e}")
            return None

    def _create_summary_prompt(self, title: str, content: str, matched_keywords: dict) -> str:
        """Create prompt for summarization."""
        keywords_str = ", ".join(matched_keywords.keys())

        prompt = f"""Analyze this offensive security article for red teamers.

Title: {title}

Content: {content[:3000]}

Matched Keywords: {keywords_str}

Provide a JSON response with:
1. "summary": 2-3 sentence summary focusing on offensive relevance
2. "key_points": Array of 3 key technical points
3. "tactical_relevance": 1 sentence on how this helps red team operations

Respond ONLY with valid JSON."""

        return prompt

    async def summarize(
        self,
        title: str,
        content: str,
        matched_keywords: dict,
    ) -> Optional[SummaryResult]:
        """Generate AI summary of article."""
        if not settings.enable_ai_summary:
            return None

        if not self.use_local and not self.use_openai:
            return None

        prompt = self._create_summary_prompt(title, content, matched_keywords)

        result_text = None
        if self.use_local:
            result_text = await self._call_local_llm(prompt)
        if not result_text and self.use_openai:
            result_text = await self._call_openai(prompt)

        if not result_text:
            return None

        try:
            # Extract JSON from response
            result_text = result_text.strip()
            if "```json" in result_text:
                result_text = result_text.split("```json")[1].split("```")[0]
            elif "```" in result_text:
                result_text = result_text.split("```")[1].split("```")[0]

            data = json.loads(result_text)

            return SummaryResult(
                summary=data.get("summary", ""),
                key_points=data.get("key_points", []),
                tactical_relevance=data.get("tactical_relevance", ""),
            )
        except json.JSONDecodeError:
            # Fallback: treat entire response as summary
            return SummaryResult(
                summary=result_text[:500],
                key_points=[],
                tactical_relevance="",
            )
        except Exception as e:
            logger.warning(f"Failed to parse summary: {e}")
            return None

    def generate_manual_summary(
        self,
        title: str,
        summary: Optional[str],
        matched_keywords: dict,
    ) -> str:
        """Generate manual summary when AI is unavailable."""
        parts = [title]

        if summary:
            parts.append(f"\n{summary[:300]}...")

        if matched_keywords:
            parts.append(f"\nKeywords: {', '.join(list(matched_keywords.keys())[:8])}")

        return "\n".join(parts)
