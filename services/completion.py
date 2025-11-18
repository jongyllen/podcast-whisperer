import subprocess
import json
import os
import requests
from typing import List, Dict, Optional
from config import settings


class CompletionService:
    def __init__(self):
        self.use_server_mode = settings.use_server_mode
        self.server_url = settings.llama_cpp_server_url or "http://localhost:8080"
        self.llama_cpp_path = settings.llama_cpp_path
        self.model_path = settings.completion_model_path
        
        if not self.use_server_mode:
            if self.llama_cpp_path:
                self.main_binary = os.path.join(self.llama_cpp_path, "main")
            else:
                self.main_binary = None
    
    def complete_server(self, prompt: str, max_tokens: int = 512) -> Dict[str, Optional[str]]:
        """
        Generate completion using llama.cpp server via HTTP
        
        Returns:
            Dict with 'content' and optionally 'reasoning_content'
        """
        try:
            response = requests.post(
                f"{self.server_url}/completion",
                json={
                    "prompt": prompt,
                    "n_predict": max_tokens,
                    "temperature": 0.7,
                    "top_p": 0.9,
                    "repeat_penalty": 1.1,
                    "reasoning_format": "auto"  # Let llama.cpp server separate reasoning automatically
                },
                timeout=120
            )
            response.raise_for_status()
            data = response.json()
            
            # Handle different response formats
            # Extract both content and reasoning_content if available
            if isinstance(data, dict):
                # Direct fields (some models return this)
                if "content" in data:
                    return {
                        "content": data["content"],
                        "reasoning_content": data.get("reasoning_content")
                    }
                # Choices format (OpenAI-compatible)
                elif "choices" in data and len(data["choices"]) > 0:
                    choice = data["choices"][0]
                    # Message format
                    if "message" in choice:
                        message = choice["message"]
                        return {
                            "content": message.get("content", ""),
                            "reasoning_content": message.get("reasoning_content")
                        }
                    # Text format (completion endpoint)
                    return {
                        "content": choice.get("text", ""),
                        "reasoning_content": None
                    }
                # Legacy text field
                elif "text" in data:
                    return {
                        "content": data["text"],
                        "reasoning_content": None
                    }
            
            raise ValueError(f"Unexpected response format: {data}")
            
        except requests.exceptions.RequestException as e:
            raise RuntimeError(f"Error calling llama.cpp server: {e}")
    
    def complete_binary(self, prompt: str, max_tokens: int = 512) -> str:
        """Generate completion using llama.cpp binary directly"""
        if not self.model_path:
            raise ValueError(
                "COMPLETION_MODEL_PATH is required for binary mode. "
                "Set it in .env or use server mode (USE_SERVER_MODE=true)."
            )
        
        if not self.main_binary or not os.path.exists(self.main_binary):
            raise FileNotFoundError(
                f"llama.cpp main binary not found at {self.main_binary}. "
                "Please set LLAMA_CPP_PATH in .env or use server mode (USE_SERVER_MODE=true)."
            )
        
        cmd = [
            self.main_binary,
            "-m", self.model_path,
            "-p", prompt,
            "-n", str(max_tokens),
            "--temp", "0.7",
            "--top-p", "0.9",
            "--repeat-penalty", "1.1"
        ]
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=True
            )
            
            output = result.stdout.strip()
            
            # Remove the prompt from output if present
            if prompt in output:
                output = output.split(prompt)[-1].strip()
            
            return output
            
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"Error running llama.cpp completion: {e.stderr}")
    
    def complete(self, prompt: str, context_chunks: List[str] = None, max_tokens: int = 512) -> Dict[str, Optional[str]]:
        """
        Generate completion using llama.cpp
        
        Args:
            prompt: The user's question/prompt
            context_chunks: List of context chunks to include in the prompt
            max_tokens: Maximum number of tokens to generate
            
        Returns:
            Dict with 'answer' and optionally 'reasoning'
        """
        # Build the full prompt with context
        if context_chunks:
            context = "\n\n".join([f"Context {i+1}: {chunk}" for i, chunk in enumerate(context_chunks)])
            full_prompt = f"""You are a helpful assistant answering questions about podcast transcripts. Give direct, concise answers.

Context from podcast transcript:
{context}

Question: {prompt}

Answer:"""
        else:
            full_prompt = prompt
        
        if self.use_server_mode:
            result = self.complete_server(full_prompt, max_tokens)
            raw_content = result["content"]
            
            # Parse the response to separate reasoning from final answer
            # This model uses special tokens like <|start|>assistant<|channel|>final<|message|>
            answer, reasoning = self._parse_response(raw_content)
            
            return {
                "answer": answer,
                "reasoning": reasoning or result.get("reasoning_content")
            }
        else:
            # Binary mode doesn't support reasoning separation
            text_response = self.complete_binary(full_prompt, max_tokens)
            answer, reasoning = self._parse_response(text_response)
            return {
                "answer": answer,
                "reasoning": reasoning
            }
    
    def _parse_response(self, raw_text: str) -> tuple[str, Optional[str]]:
        """
        Parse model response to separate reasoning from final answer
        
        Returns:
            Tuple of (answer, reasoning)
        """
        import logging
        logger = logging.getLogger(__name__)
        
        logger.info(f"Raw response to parse: {raw_text[:200]}...")  # Log first 200 chars
        
        # Check for the special token pattern: <|channel|>final<|message|>
        final_marker = "<|channel|>final<|message|>"
        
        if final_marker in raw_text:
            logger.info("Found final marker, splitting...")
            # Split at the final marker
            parts = raw_text.split(final_marker)
            if len(parts) > 1:
                reasoning = parts[0].strip()
                answer = parts[1].strip()
                
                # Clean up reasoning (remove <|end|><|start|>assistant prefix if present)
                reasoning = reasoning.replace("<|end|><|start|>assistant", "").strip()
                
                # Clean up answer (remove trailing tokens)
                answer = answer.split("<|end|>")[0].strip()
                
                logger.info(f"Extracted reasoning length: {len(reasoning)}, answer: {answer[:100]}...")
                return answer, reasoning if reasoning else None
        
        logger.info("No final marker found, returning as-is")
        # Fallback: no special tokens, return as-is
        return raw_text.strip(), None


completion_service = CompletionService()

