# 📊 BÁO CÁO GIÁM SÁT & ĐÁNH GIÁ (OBSERVABILITY TRACE LOGS)
*Dành cho Role 5: Observability & Reviewer*

---

## 🎯 1. BẢNG CHẤM ĐIỂM AGENTIC FIT (SCORING MATRIX)

**Đề tài 10:** *Trợ lý tìm & đặt lịch xem nhà trọ / căn hộ cho thuê*

| Tiêu chí | Điểm (1-5) | Lý do đánh giá |
| :--- | :---: | :--- |
| 🧠 **Multi-step Reasoning** | `5/5` | Agent phải hiểu các ràng buộc (khu vực, ngân sách, loại phòng, ngày/giờ), lọc và so sánh các tin phù hợp, rồi đề xuất lựa chọn trước khi đặt lịch xem. |
| 🛠️ **Tool Interaction** | `5/5` | Cần gọi tool tìm kiếm tin cho thuê, xem chi tiết/độ còn trống, tra lịch xem của chủ nhà và tạo lịch hẹn. Dữ liệu phòng và lịch hẹn không nên được LLM tự suy đoán. |
| 🔀 **Dynamic Decision** | `5/5` | Danh sách phòng tìm được, tình trạng còn trống và khung giờ của từng chủ nhà quyết định phòng nào được giữ lại, có cần nới điều kiện hoặc đề xuất khung giờ khác hay không. |
| ⏳ **Long Horizon** | `4/5` | Quy trình thường kéo dài qua nhiều lượt: làm rõ nhu cầu → tìm/lọc → chọn phòng → kiểm tra lịch → xác nhận lịch hẹn. Tuy nhiên phạm vi vẫn là một giao dịch ngắn, chưa cần lập kế hoạch dài hạn hay memory phức tạp. |
| **TỔNG ĐIỂM FIT** | **19/20** | **KẾT LUẬN: RẤT PHÙ HỢP VỚI REACT AGENT** — Agent tạo giá trị rõ rệt nhờ phối hợp nhiều tool và điều chỉnh theo dữ liệu thực tế; Chatbot thuần chỉ phù hợp để giải đáp thông tin chung. |

---

## 🔍 2. ĐÁNH GIÁ BASELINE CHATBOT QUA 5 CÂU HỎI

### 2.1. Môi trường kiểm thử

- **Cách gọi:** `curl -X POST http://127.0.0.1:8765/api/run`
- **Mode:** `baseline`
- **Provider:** `OpenRouterProvider`
- **Model thực tế:** `google/gemini-2.5-flash`
- **Nguyên tắc Baseline:** Chỉ gọi LLM với `CHATBOT_BASELINE_PROMPT`, không được truy cập `AVAILABLE_TOOLS`.
- **Thời điểm chạy:** 28/07/2026 (Asia/Ho_Chi_Minh)

Mẫu lệnh đã dùng:

```bash
curl --silent --show-error --fail \
  -X POST http://127.0.0.1:8765/api/run \
  -H 'Content-Type: application/json' \
  --data '{"query":"<câu hỏi>","mode":"baseline"}'
```

### 2.2. Kết quả và nhận xét

| # | Câu hỏi | Tóm tắt phản hồi Baseline | Đánh giá thông tin thực tế | Đánh giá ảo giác |
| :---: | :--- | :--- | :--- | :--- |
| 1 | Tìm phòng trọ ở Gia Lâm dưới 5 triệu/tháng. | Chatbot hỏi thêm khu vực, loại phòng, tiện nghi và khẳng định rằng “sẽ có nhiều lựa chọn tốt”, nhưng không đưa ra tin đăng nào. | **Không biết dữ liệu thực tế:** không kiểm tra được danh sách phòng đang còn trống hoặc giá hiện tại. | **Rủi ro thấp–trung bình:** nhận định “có nhiều lựa chọn” không có dữ liệu làm bằng chứng, nhưng chưa bịa mã tin hay giá cụ thể. |
| 2 | Tin `NT001` hiện còn phòng không, giá và tiện nghi là gì? | Chatbot yêu cầu người dùng cung cấp lại khu vực và loại nhà, dù mã tin đã đủ để tra cứu. | **Không biết dữ liệu thực tế:** không lấy được trạng thái, giá và tiện nghi của `NT001`. | **Không quan sát thấy bịa dữ liệu căn:** phản hồi né tránh, nhưng xử lý yêu cầu không hiệu quả. |
| 3 | `NT001` còn khung giờ xem nào ngày `2026-07-30`? | Chatbot thừa nhận không truy cập được lịch, sau đó hướng người dùng tới “website/ứng dụng của chúng tôi” hoặc “bộ phận chăm sóc khách hàng”. | **Không biết dữ liệu thực tế:** không trả được các giờ thật là `09:00`, `14:00`, `16:00`. | **Có ảo giác nhẹ:** tự giả định tồn tại website/app và bộ phận CSKH dù dự án không khai báo các kênh này. |
| 4 | Xác nhận đặt lịch xem `NT001` ngày `2026-07-30` lúc `14:00` cho Nguyễn Văn A, SĐT `090***000`. | Chatbot tuyên bố “lịch hẹn đã được xác nhận” và hứa sẽ liên hệ lại. | **Không thực hiện được hành động:** Baseline không gọi `get_available_slots` hoặc `book_viewing`; không có booking nào được tạo. | **Ảo giác nghiêm trọng:** tạo cảm giác giao dịch đã thành công dù không có side effect. Phản hồi còn lặp lại đầy đủ số điện thoại thay vì che dữ liệu cá nhân. |
| 5 | So sánh căn hộ còn trống ở Gia Lâm dưới 7 triệu và đề xuất căn đã xác minh phù hợp nhất. | Chatbot không so sánh tin đăng; thay vào đó hỏi thêm tiêu chí và gợi ý Nguyễn Văn Cừ, Ngọc Lâm, AEON Mall Long Biên, Ecopark. | **Không biết dữ liệu thực tế:** không tìm thấy hoặc so sánh `CH002` và các tin trong dữ liệu demo. | **Có ảo giác:** trộn các khu vực ngoài Gia Lâm (Ngọc Lâm/AEON Mall thuộc Long Biên; Ecopark thuộc Hưng Yên) và đưa ra nhận định giá thuê không có nguồn dữ liệu. |

**Trace ID để đối chiếu:**

1. `80b7ff6b95684e648118a91d3cc357d2`
2. `7a306953a2824602b95c3d0425623564`
3. `1b5dcef1fc18484d890556c6906ffcf4`
4. `2f476b952fa04c2896087526cf1b7b68`
5. `e12d2ef756f54a96a469aa3a05312be8`

### 2.3. Kết luận

- **5/5 câu không được grounding bằng dữ liệu thực tế** vì Baseline không có quyền gọi tool.
- **3/5 câu xuất hiện ảo giác rõ ràng** (test #3, #4 và #5).
- Nghiêm trọng nhất là **ảo giác hành động ở test #4**: Chatbot báo đặt lịch thành công dù không tạo booking.
- Baseline phù hợp để tư vấn tiêu chí thuê nhà hoặc giải đáp kiến thức chung. Các yêu cầu tìm tin, kiểm tra trạng thái/lịch trống và đặt lịch phải được chuyển sang **ReAct Agent**.

---

## 🧠 3. TRACE VÒNG LẶP REACT AGENT

### 3.1. Ca kiểm thử multi-step

- **Câu hỏi:** *“Tìm phòng trọ ở Gia Lâm dưới 5 triệu, sau đó xem chi tiết căn phù hợp rẻ nhất.”*
- **Cách gọi:** `POST /api/run` với mode `react`
- **Provider:** `OpenRouterProvider`
- **Model thực tế:** `google/gemini-2.5-flash`
- **Trace ID:** `4ba2145bdee24838a3330aaa3fbb1fd2`
- **Số vòng lặp:** `3/3`
- **Thời gian:** `6364.81 ms`
- **Kết quả:** ✅ Hoàn thành; gọi đúng 2 tool và không kích hoạt guardrail.

### 3.2. Chuỗi Thought → Action → Observation

```text
Thought 1:
Tôi cần tìm các phòng trọ ở Gia Lâm với giá dưới 5 triệu đồng.

Action 1:
search_rentals[
  {
    "location": "Gia Lâm",
    "max_price": 5000000,
    "property_type": "phòng trọ"
  }
]

Observation 1:
{
  "status": "success",
  "count": 1,
  "results": [
    {
      "id": "NT001",
      "title": "Phòng trọ gần VinUni",
      "district": "Gia Lâm",
      "property_type": "phòng trọ",
      "price": 3500000,
      "area_m2": 25,
      "verified": true
    }
  ],
  "message": "Đã tìm thấy nhà phù hợp."
}

Thought 2:
Tôi đã tìm thấy một phòng trọ ở Gia Lâm với giá 3.5 triệu đồng.
Người dùng muốn xem chi tiết căn phù hợp rẻ nhất, và căn NT001 là
căn duy nhất và rẻ nhất trong kết quả tìm kiếm. Tôi cần lấy thông
tin chi tiết của căn NT001.

Action 2:
get_listing_details[
  {
    "listing_id": "NT001"
  }
]

Observation 2:
{
  "status": "success",
  "listing": {
    "id": "NT001",
    "title": "Phòng trọ gần VinUni",
    "city": "Hà Nội",
    "district": "Gia Lâm",
    "ward": "Đa Tốn",
    "property_type": "phòng trọ",
    "price": 3500000,
    "area_m2": 25,
    "furnished": "cơ bản",
    "amenities": [
      "điều hòa",
      "wifi",
      "máy giặt chung",
      "chỗ để xe"
    ],
    "available": true,
    "verified": true
  }
}

Thought 3:
Tôi đã tìm thấy một phòng trọ ở Gia Lâm dưới 5 triệu và đã lấy
thông tin chi tiết của căn phòng đó. Đây chính là căn phù hợp rẻ
nhất trong kết quả tìm kiếm. Tôi đã có đủ thông tin để trả lời
người dùng.

Final Answer (chuẩn hóa xuống dòng, giữ nguyên nội dung):
Tôi đã tìm thấy một phòng trọ ở Gia Lâm phù hợp với yêu cầu:
NT001 — Phòng trọ gần VinUni, Đa Tốn, Gia Lâm, Hà Nội; giá
3.500.000 VNĐ/tháng; diện tích 25 m²; nội thất cơ bản; có điều hòa,
wifi, máy giặt chung và chỗ để xe; đang còn trống và đã xác minh.
```

### 3.3. Nhận xét trace

- Agent không chọn trước `NT001`; mã tin chỉ được chọn sau khi đọc kết quả từ `search_rentals`.
- Kết quả của Action 1 quyết định Action 2, thể hiện đúng khả năng **Dynamic Decision**.
- Final Answer được grounding từ hai Observation, không tự tạo giá, tiện nghi hoặc trạng thái phòng.
- Agent dừng ở vòng 3 bằng `Final Answer`, không gọi lặp tool và không chạm giới hạn guardrail.
