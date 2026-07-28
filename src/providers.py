"""
🔌 MULTI-PROVIDER LLM ADAPTER (OpenAI, Gemini, Anthropic, OpenRouter & Offline Mock)
Hỗ trợ chuyển đổi linh hoạt giữa các nhà cung cấp AI chỉ bằng cách đổi biến môi trường LLM_PROVIDER.
"""

import os
import sys
import json
import requests
from dotenv import load_dotenv

# Đảm bảo in ra Tiếng Việt và Emojis không bị lỗi trên Windows Console
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

load_dotenv()

class BaseLLMProvider:
    """Interface cơ sở cho tất cả các LLM Provider"""
    def generate(self, prompt: str, system_prompt: str = "") -> str:
        raise NotImplementedError


class GeminiProvider(BaseLLMProvider):
    """Google Gemini Provider"""
    def __init__(self, api_key: str = None, model: str = None):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model_name = model or os.getenv("LLM_MODEL") or "gemini-2.5-flash"
        
    def generate(self, prompt: str, system_prompt: str = "") -> str:
        if not self.api_key or self.api_key == "your_gemini_api_key_here":
            return "[Gemini Error]: Chưa cấu hình GEMINI_API_KEY trong file .env!"
        try:
            from google import genai
            client = genai.Client(api_key=self.api_key)
            contents = f"{system_prompt}\n\n{prompt}" if system_prompt else prompt
            response = client.models.generate_content(
                model=self.model_name,
                contents=contents
            )
            return response.text
        except Exception as e:
            return f"[Gemini Exception]: {str(e)}"


class OpenAIProvider(BaseLLMProvider):
    """OpenAI Provider (GPT-4o, GPT-3.5-turbo, etc.)"""
    def __init__(self, api_key: str = None, model: str = None):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.model_name = model or os.getenv("LLM_MODEL") or "gpt-4o-mini"
        
    def generate(self, prompt: str, system_prompt: str = "") -> str:
        if not self.api_key or self.api_key == "your_openai_api_key_here":
            return "[OpenAI Error]: Chưa cấu hình OPENAI_API_KEY trong file .env!"
        try:
            import openai
            client = openai.OpenAI(api_key=self.api_key)
            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": prompt})
            
            response = client.chat.completions.create(
                model=self.model_name,
                messages=messages
            )
            return response.choices[0].message.content
        except Exception as e:
            return f"[OpenAI Exception]: {str(e)}"


class AnthropicProvider(BaseLLMProvider):
    """Anthropic Claude Provider (Claude 3.5 Sonnet, Claude 3 Haiku)"""
    def __init__(self, api_key: str = None, model: str = None):
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self.model_name = model or os.getenv("LLM_MODEL") or "claude-3-haiku-20240307"
        
    def generate(self, prompt: str, system_prompt: str = "") -> str:
        if not self.api_key or self.api_key == "your_anthropic_api_key_here":
            return "[Anthropic Error]: Chưa cấu hình ANTHROPIC_API_KEY trong file .env!"
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=self.api_key)
            kwargs = {
                "model": self.model_name,
                "max_tokens": 1000,
                "messages": [{"role": "user", "content": prompt}]
            }
            if system_prompt:
                kwargs["system"] = system_prompt
                
            response = client.messages.create(**kwargs)
            return response.content[0].text
        except Exception as e:
            return f"[Anthropic Exception]: {str(e)}"


class OpenRouterProvider(BaseLLMProvider):
    """OpenRouter Provider (Hỗ trợ gọi mọi model qua OpenRouter API)"""
    def __init__(self, api_key: str = None, model: str = None):
        self.api_key = api_key or os.getenv("OPENROUTER_API_KEY")
        self.model_name = model or os.getenv("LLM_MODEL") or "google/gemini-2.5-flash"
        
    def generate(self, prompt: str, system_prompt: str = "") -> str:
        if not self.api_key or self.api_key == "your_openrouter_api_key_here":
            return "[OpenRouter Error]: Chưa cấu hình OPENROUTER_API_KEY trong file .env!"
        try:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json"
            }
            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": prompt})
            
            payload = {
                "model": self.model_name,
                "messages": messages
            }
            res = requests.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload, timeout=30)
            if res.status_code == 200:
                data = res.json()
                return data["choices"][0]["message"]["content"]
            else:
                return f"[OpenRouter API Error {res.status_code}]: {res.text}"
        except Exception as e:
            return f"[OpenRouter Exception]: {str(e)}"


class MockProvider(BaseLLMProvider):
    """Offline Mock Provider (Cho bài test không cần kết nối API)"""
    def generate(self, prompt: str, system_prompt: str = "") -> str:
        text = prompt.lower()
        system_text = system_prompt.lower()
        if "chatbot trợ lý tìm" in system_text and any(
            keyword in text
            for keyword in ["phòng", "nhà trọ", "căn hộ", "lịch xem"]
        ):
            return (
                "Tôi có thể gợi ý tiêu chí chọn nhà, nhưng ở chế độ Chatbot "
                "tôi không được truy cập dữ liệu tin đăng hoặc lịch xem thực tế. "
                "Vui lòng dùng ReAct Agent để tra cứu."
            )
        if "react agent" in system_text:
            if '"count": 0' in text or '"results": []' in text:
                return (
                    "Thought: Kết quả tìm kiếm không có tin phòng phù hợp.\n"
                    "Final Answer: Không có thông tin phòng phù hợp."
                )
            if "xác nhận đặt lịch" in text:
                if '"booking_id"' in text:
                    return (
                        "Thought: Observation xác nhận booking đã được tạo thành công.\n"
                        "Final Answer: Đã đặt lịch xem nhà thành công theo thông tin đã xác nhận."
                    )
                if '"available_slots"' in text:
                    return (
                        "Thought: Khung giờ 14:00 còn trống và người dùng đã xác nhận, "
                        "tôi có thể tạo booking.\n"
                        'Action: book_viewing[{"listing_id":"NT001",'
                        '"viewing_date":"2026-07-30","viewing_time":"14:00",'
                        '"customer_name":"Nguyễn Văn A","phone":"0900000000",'
                        '"confirmed":true}]'
                    )
                return (
                    "Thought: Trước khi đặt lịch, tôi cần kiểm tra khung giờ người dùng "
                    "chọn còn trống.\n"
                    'Action: get_available_slots[{"listing_id":"NT001",'
                    '"viewing_date":"2026-07-30"}]'
                )

            if '"listing":' in text:
                return (
                    "Thought: Tôi đã có đầy đủ dữ liệu chi tiết từ tool.\n"
                    "Final Answer: NT001 là phòng trọ gần VinUni, diện tích 25 m², "
                    "giá 3.500.000 VNĐ/tháng, đã xác minh và đang còn khả dụng."
                )
            if '"results":' in text:
                if "chi tiết" in text:
                    return (
                        "Thought: Kết quả tìm kiếm cho thấy NT001 phù hợp và rẻ nhất; "
                        "tôi cần lấy chi tiết tin này.\n"
                        'Action: get_listing_details[{"listing_id":"NT001"}]'
                    )
                return (
                    "Thought: Observation đã cung cấp danh sách phù hợp.\n"
                    "Final Answer: Tìm thấy NT001 — Phòng trọ gần VinUni, 25 m², "
                    "giá 3.500.000 VNĐ/tháng và đã xác minh."
                )
            if "khung giờ" in text or "giờ xem" in text:
                if '"available_slots"' in text:
                    return (
                        "Thought: Tôi đã có lịch trống chính xác từ tool.\n"
                        "Final Answer: NT001 còn các khung giờ 09:00, 14:00 và 16:00 "
                        "ngày 2026-07-30."
                    )
                return (
                    "Thought: Tôi cần kiểm tra lịch trống của tin đăng theo ngày yêu cầu.\n"
                    'Action: get_available_slots[{"listing_id":"NT001",'
                    '"viewing_date":"2026-07-30"}]'
                )
            if "chi tiết" in text and "nt001" in text:
                return (
                    "Thought: Tôi cần dữ liệu chi tiết của mã tin NT001.\n"
                    'Action: get_listing_details[{"listing_id":"NT001"}]'
                )
            if any(keyword in text for keyword in ["tìm phòng", "phòng trọ", "căn hộ"]):
                location = "Trung Quốc" if "trung quốc" in text else "Gia Lâm"
                return (
                    "Thought: Tôi cần tìm dữ liệu phòng đang khả dụng theo khu vực và ngân sách.\n"
                    f'Action: search_rentals[{{"location":"{location}",'
                    '"max_price":5000000,"property_type":"phòng trọ"}]'
                )
            return (
                "Thought: Yêu cầu này không cần gọi tool.\n"
                "Final Answer: Tôi có thể hỗ trợ tìm và đặt lịch xem nhà khi bạn "
                "cung cấp khu vực, ngân sách hoặc mã tin."
            )
        if "thời tiết" in text and "hà nội" in text:
            return "Thought: Cần tra cứu thời tiết Hà Nội.\nAction: get_weather['Hà Nội']"
        return "🤖 [Mock Provider]: Phản hồi giả lập offline cho bài test."


def get_llm_provider(provider_name: str = None) -> BaseLLMProvider:
    """Factory function tự chọn Provider từ biến môi trường LLM_PROVIDER"""
    name = (provider_name or os.getenv("LLM_PROVIDER") or "mock").lower().strip()
    
    if name == "gemini":
        return GeminiProvider()
    elif name == "openai":
        return OpenAIProvider()
    elif name == "anthropic":
        return AnthropicProvider()
    elif name == "openrouter":
        return OpenRouterProvider()
    else:
        return MockProvider()


if __name__ == "__main__":
    print("=== TEST MULTI-PROVIDER LLM ADAPTER ===")
    provider = get_llm_provider()
    print(f"✅ Provider đang dùng: {provider.__class__.__name__}")
    print(f"🤖 User Query: Hello")
    print(f"💬 Response  : {provider.generate('Hello')}")
