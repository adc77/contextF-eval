from openai import AsyncOpenAI
from typing import List
import logging

from dotenv import load_dotenv
import os
load_dotenv()


logger = logging.getLogger(__name__)

class OpenAIClient:
    """Client for OpenAI API interactions."""
    
    def __init__(self):
        self.client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    
    async def generate_embedding(self, text: str, model: str = "text-embedding-3-small") -> List[float]:
        """Generate embedding for text."""
        try:
            
            response = await self.client.embeddings.create(
                model=model,
                dimensions=1024,
                input=text,
                encoding_format="float"
            )
            return response.data[0].embedding
        except Exception as e:
            logger.error(f"Error generating embedding: {e}")
            raise
    
    async def chat_completion(self, prompt: str, model: str, temperature: float = 0.5, max_tokens: int = None) -> str:
        """Generate chat completion."""
        try:
            kwargs = {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": temperature
            }
            
            if max_tokens:
                kwargs["max_completion_tokens"] = max_tokens
            
            response = await self.client.chat.completions.create(**kwargs)
            
            # Check if response is valid
            if response and response.choices and len(response.choices) > 0:
                output_text = response.choices[0].message.content
                if output_text is not None:
                    output_text = output_text.strip()
                    return output_text
            
            logger.error("Received an invalid response from OpenAI API.")
            return ""
            
        except Exception as e:
            logger.error(f"Error in chat completion: {e}")
            raise