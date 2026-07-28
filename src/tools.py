"""
🛠️ TOOL REGISTRY & SCHEMAS (Dành cho Role 2: Tool & Spec Engineer)
Nơi khai báo tất cả các "món đồ nghề" mà ReAct Agent có thể gọi.
"""

import json

# =============================================================================
# MỐC 1 - DANH SÁCH TOOL CHO ĐỀ TÀI:
# "TRỢ LÝ TÌM & ĐẶT LỊCH XEM NHÀ TRỌ / CĂN HỘ CHO THUÊ"
# =============================================================================
# Ở Mốc 1, nhóm mới xác định tên, mục đích và đầu vào dự kiến của các tool.
# Phần triển khai hàm, docstring chi tiết và xử lý lỗi sẽ được thực hiện ở Mốc 2-3.
PLANNED_RENTAL_TOOLS = {
    "search_rentals": {
        "purpose": "Tìm phòng trọ/căn hộ phù hợp với khu vực, ngân sách và loại nhà.",
        "expected_inputs": ["location", "max_price", "property_type"],
    },
    "get_listing_details": {
        "purpose": "Lấy thông tin chi tiết của một tin cho thuê theo mã tin đăng.",
        "expected_inputs": ["listing_id"],
    },
    "get_available_slots": {
        "purpose": "Kiểm tra các ngày và khung giờ xem nhà còn trống.",
        "expected_inputs": ["listing_id", "viewing_date"],
    },
    "book_viewing": {
        "purpose": "Đặt lịch xem nhà sau khi người dùng đã chọn và xác nhận khung giờ.",
        "expected_inputs": [
            "listing_id",
            "viewing_date",
            "viewing_time",
            "customer_name",
            "phone",
            "confirmed",
        ],
    },
}


# Dữ liệu deterministic phục vụ demo và kiểm thử độc lập ở Mốc 2.
# Khi chuyển sang SQLite, giữ nguyên chữ ký các hàm và thay phần đọc dữ liệu bên trong.
RENTAL_LISTINGS = [
    {
        "id": "NT001",
        "title": "Phòng trọ gần VinUni",
        "city": "Hà Nội",
        "district": "Gia Lâm",
        "ward": "Đa Tốn",
        "property_type": "phòng trọ",
        "price": 3500000,
        "area_m2": 25,
        "furnished": "cơ bản",
        "amenities": ["điều hòa", "wifi", "máy giặt chung", "chỗ để xe"],
        "available": True,
        "verified": True,
    },
    {
        "id": "CH002",
        "title": "Căn hộ studio Vinhomes Ocean Park",
        "city": "Hà Nội",
        "district": "Gia Lâm",
        "ward": "Đa Tốn",
        "property_type": "căn hộ studio",
        "price": 6500000,
        "area_m2": 35,
        "furnished": "đầy đủ",
        "amenities": ["điều hòa", "tủ lạnh", "máy giặt", "bếp", "ban công"],
        "available": True,
        "verified": True,
    },
    {
        "id": "NT003",
        "title": "Phòng trọ giá rẻ Kiêu Kỵ",
        "city": "Hà Nội",
        "district": "Gia Lâm",
        "ward": "Kiêu Kỵ",
        "property_type": "phòng trọ",
        "price": 2500000,
        "area_m2": 18,
        "furnished": "không nội thất",
        "amenities": ["wifi", "chỗ để xe"],
        "available": False,
        "verified": True,
    },
    {
        "id": "CC004",
        "title": "Căn hộ mini Cầu Giấy",
        "city": "Hà Nội",
        "district": "Cầu Giấy",
        "ward": "Dịch Vọng Hậu",
        "property_type": "căn hộ mini",
        "price": 5200000,
        "area_m2": 30,
        "furnished": "đầy đủ",
        "amenities": ["điều hòa", "tủ lạnh", "bếp", "thang máy"],
        "available": True,
        "verified": False,
    },
]

VIEWING_SLOTS = {
    "NT001": {
        "2026-07-30": ["09:00", "14:00", "16:00"],
        "2026-07-31": ["10:00", "15:00"],
    },
    "CH002": {
        "2026-07-30": ["08:30", "13:30"],
        "2026-08-01": ["09:00", "11:00", "16:30"],
    },
    "CC004": {"2026-08-01": ["10:00", "14:00", "17:00"]},
}

VIEWING_BOOKINGS = []


def _to_json(payload: dict) -> str:
    """Chuyển kết quả tool thành JSON Unicode để Agent dùng làm Observation."""
    return json.dumps(payload, ensure_ascii=False)


def _find_listing(listing_id: str):
    """Tìm một tin đăng theo mã; trả về None nếu không tồn tại."""
    normalized_id = str(listing_id).strip().upper()
    return next(
        (item for item in RENTAL_LISTINGS if item["id"] == normalized_id),
        None,
    )


def search_rentals(
    location: str,
    max_price: int,
    property_type: str = "",
) -> str:
    """Tìm phòng trọ hoặc căn hộ phù hợp với nhu cầu của người dùng.

    Tool này nên được Agent gọi đầu tiên khi người dùng muốn tìm chỗ ở.
    Kết quả chỉ bao gồm các tin đăng đang còn khả dụng và được sắp xếp
    theo giá thuê tăng dần.

    Args:
        location (str): Khu vực cần tìm, có thể là thành phố, quận/huyện,
            phường/xã hoặc từ khóa trong tiêu đề; ví dụ ``"Gia Lâm"``.
        max_price (int): Giá thuê tối đa mỗi tháng, tính bằng VNĐ và phải
            lớn hơn 0; ví dụ ``5000000``.
        property_type (str): Loại bất động sản mong muốn, ví dụ
            ``"phòng trọ"`` hoặc ``"căn hộ studio"``. Để trống nếu không
            muốn lọc theo loại nhà.

    Returns:
        str: Chuỗi JSON có ``status``, ``count`` và ``results``. Mỗi kết quả
        chứa mã tin, tiêu đề, khu vực, loại nhà, giá, diện tích và trạng thái
        xác minh. Nếu đầu vào không hợp lệ, trả JSON ``status=error`` thay vì
        phát sinh exception.

    Side effects:
        Không thay đổi dữ liệu (read-only).

    Example:
        ``search_rentals("Gia Lâm", 5000000, "phòng trọ")``
    """
    if not isinstance(location, str) or not location.strip():
        return _to_json({
            "status": "error",
            "error_code": "INVALID_LOCATION",
            "message": "Khu vực tìm kiếm không được để trống.",
        })
    if isinstance(max_price, bool) or not isinstance(max_price, (int, float)) or max_price <= 0:
        return _to_json({
            "status": "error",
            "error_code": "INVALID_PRICE",
            "message": "Giá thuê tối đa phải là số lớn hơn 0.",
        })
    if not isinstance(property_type, str):
        return _to_json({
            "status": "error",
            "error_code": "INVALID_PROPERTY_TYPE",
            "message": "Loại nhà phải là chuỗi ký tự.",
        })

    location_query = location.strip().casefold()
    type_query = property_type.strip().casefold()
    results = []

    for listing in RENTAL_LISTINGS:
        searchable_location = " ".join([
            listing["city"],
            listing["district"],
            listing["ward"],
            listing["title"],
        ]).casefold()
        matches_location = location_query in searchable_location
        matches_price = listing["price"] <= max_price
        matches_type = not type_query or type_query in listing["property_type"].casefold()

        if listing["available"] and matches_location and matches_price and matches_type:
            results.append({
                "id": listing["id"],
                "title": listing["title"],
                "district": listing["district"],
                "property_type": listing["property_type"],
                "price": listing["price"],
                "area_m2": listing["area_m2"],
                "verified": listing["verified"],
            })

    results.sort(key=lambda item: item["price"])
    return _to_json({
        "status": "success",
        "count": len(results),
        "results": results,
        "message": (
            "Đã tìm thấy nhà phù hợp."
            if results
            else "Không tìm thấy nhà phù hợp với các tiêu chí."
        ),
    })


def get_listing_details(listing_id: str) -> str:
    """Lấy thông tin đầy đủ của một tin cho thuê theo mã tin đăng.

    Agent nên gọi tool này sau ``search_rentals`` khi người dùng muốn xem
    tiện nghi, nội thất, diện tích hoặc trạng thái của một căn cụ thể.

    Args:
        listing_id (str): Mã tin đăng duy nhất, ví dụ ``"NT001"``.

    Returns:
        str: Chuỗi JSON chứa toàn bộ thông tin tin đăng. Nếu mã không tồn tại,
        trả JSON lỗi ``LISTING_NOT_FOUND``; nếu mã trống hoặc sai kiểu, trả
        JSON lỗi ``INVALID_LISTING_ID``.

    Side effects:
        Không thay đổi dữ liệu (read-only).

    Example:
        ``get_listing_details("NT001")``
    """
    if not isinstance(listing_id, str) or not listing_id.strip():
        return _to_json({
            "status": "error",
            "error_code": "INVALID_LISTING_ID",
            "message": "Mã tin đăng không được để trống.",
        })

    listing = _find_listing(listing_id)
    if listing is None:
        return _to_json({
            "status": "error",
            "error_code": "LISTING_NOT_FOUND",
            "message": f"Không tìm thấy tin đăng '{listing_id}'.",
        })

    return _to_json({"status": "success", "listing": listing})


def get_available_slots(listing_id: str, viewing_date: str) -> str:
    """Kiểm tra các khung giờ xem nhà còn trống trong một ngày.

    Tool chỉ dùng để đọc lịch. Agent nên gọi sau khi người dùng đã chọn được
    một tin đăng và cung cấp ngày muốn đi xem.

    Args:
        listing_id (str): Mã tin đăng duy nhất, ví dụ ``"NT001"``.
        viewing_date (str): Ngày muốn xem nhà theo định dạng ISO
            ``YYYY-MM-DD``; ví dụ ``"2026-07-30"``.

    Returns:
        str: Chuỗi JSON chứa ``available_slots``. Nếu tin không tồn tại, đã
        hết phòng hoặc không có lịch trong ngày yêu cầu, trả JSON lỗi có
        ``error_code`` và thông báo rõ ràng.

    Side effects:
        Không thay đổi dữ liệu (read-only).

    Example:
        ``get_available_slots("NT001", "2026-07-30")``
    """
    if not isinstance(listing_id, str) or not listing_id.strip():
        return _to_json({
            "status": "error",
            "error_code": "INVALID_LISTING_ID",
            "message": "Mã tin đăng không được để trống.",
        })
    if not isinstance(viewing_date, str) or not viewing_date.strip():
        return _to_json({
            "status": "error",
            "error_code": "INVALID_DATE",
            "message": "Ngày xem nhà phải có định dạng YYYY-MM-DD.",
        })

    listing = _find_listing(listing_id)
    if listing is None:
        return _to_json({
            "status": "error",
            "error_code": "LISTING_NOT_FOUND",
            "message": f"Không tìm thấy tin đăng '{listing_id}'.",
        })
    if not listing["available"]:
        return _to_json({
            "status": "error",
            "error_code": "LISTING_UNAVAILABLE",
            "message": "Tin đăng hiện không còn khả dụng để đặt lịch xem.",
        })

    normalized_id = listing["id"]
    slots = VIEWING_SLOTS.get(normalized_id, {}).get(viewing_date.strip(), [])
    return _to_json({
        "status": "success",
        "listing_id": normalized_id,
        "viewing_date": viewing_date.strip(),
        "available_slots": slots,
        "message": (
            "Đã tìm thấy các khung giờ còn trống."
            if slots
            else "Không còn khung giờ trống trong ngày được chọn."
        ),
    })


def book_viewing(
    listing_id: str,
    viewing_date: str,
    viewing_time: str,
    customer_name: str,
    phone: str,
    confirmed: bool = False,
) -> str:
    """Đặt lịch xem nhà sau khi người dùng xác nhận đầy đủ thông tin.

    Đây là tool có side effect. Agent chỉ được gọi sau khi đã dùng
    ``get_available_slots`` và người dùng xác nhận rõ căn, ngày, giờ, họ tên
    và số điện thoại. Trong bản demo, booking được lưu trong bộ nhớ và sẽ
    được đặt lại khi chương trình khởi động lại.

    Args:
        listing_id (str): Mã tin đăng cần xem, ví dụ ``"NT001"``.
        viewing_date (str): Ngày xem theo định dạng ``YYYY-MM-DD``.
        viewing_time (str): Khung giờ xem theo định dạng ``HH:MM``.
        customer_name (str): Họ tên người đặt lịch, không được để trống.
        phone (str): Số điện thoại liên hệ, không được để trống.
        confirmed (bool): Phải bằng ``True`` để chứng minh người dùng đã xác
            nhận thao tác đặt lịch.

    Returns:
        str: Chuỗi JSON chứa mã booking và thông tin lịch nếu thành công.
        Nếu chưa xác nhận, tin không tồn tại hoặc giờ không còn trống, trả
        JSON lỗi và không tạo booking.

    Side effects:
        Thêm một bản ghi vào ``VIEWING_BOOKINGS`` và xóa khung giờ vừa đặt
        khỏi ``VIEWING_SLOTS`` trong phiên chạy hiện tại.

    Example:
        ``book_viewing("NT001", "2026-07-30", "14:00",``
        ``"Nguyễn Văn A", "0900000000", confirmed=True)``
    """
    if confirmed is not True:
        return _to_json({
            "status": "error",
            "error_code": "CONFIRMATION_REQUIRED",
            "message": "Cần người dùng xác nhận căn, ngày và giờ trước khi đặt lịch.",
        })
    if not all(
        isinstance(value, str) and value.strip()
        for value in [listing_id, viewing_date, viewing_time, customer_name, phone]
    ):
        return _to_json({
            "status": "error",
            "error_code": "MISSING_REQUIRED_FIELD",
            "message": "Thông tin đặt lịch không được để trống.",
        })

    listing = _find_listing(listing_id)
    if listing is None:
        return _to_json({
            "status": "error",
            "error_code": "LISTING_NOT_FOUND",
            "message": f"Không tìm thấy tin đăng '{listing_id}'.",
        })

    normalized_date = viewing_date.strip()
    normalized_time = viewing_time.strip()
    slots = VIEWING_SLOTS.get(listing["id"], {}).get(normalized_date, [])
    if normalized_time not in slots:
        return _to_json({
            "status": "error",
            "error_code": "SLOT_UNAVAILABLE",
            "message": "Khung giờ đã được đặt hoặc không tồn tại.",
        })

    booking = {
        "booking_id": f"BK{len(VIEWING_BOOKINGS) + 1:03d}",
        "listing_id": listing["id"],
        "viewing_date": normalized_date,
        "viewing_time": normalized_time,
        "customer_name": customer_name.strip(),
        "phone": phone.strip(),
        "status": "confirmed",
    }
    VIEWING_BOOKINGS.append(booking)
    slots.remove(normalized_time)

    public_booking = dict(booking)
    public_booking["phone"] = f"{booking['phone'][:3]}***{booking['phone'][-3:]}"
    return _to_json({
        "status": "success",
        "message": "Đặt lịch xem nhà thành công.",
        "booking": public_booking,
    })


# Các tool mẫu cũ được giữ tạm thời để app.py hiện tại vẫn chạy ở Mốc 2.
def get_weather(location: str) -> str:
    """
    Tra cứu thời tiết hiện tại của một thành phố.
    
    Args:
        location (str): Tên thành phố (Ví dụ: 'Hà Nội', 'TP.HCM', 'Đà Nẵng')
        
    Returns:
        str: Thông tin thời tiết chi tiết
    """
    loc_lower = location.lower()
    if "hà nội" in loc_lower or "ha noi" in loc_lower:
        return "Thời tiết Hà Nội: 28°C, Nắng nhẹ, Độ ẩm 65%."
    elif "hồ chí minh" in loc_lower or "tp.hcm" in loc_lower or "hcm" in loc_lower:
        return "Thời tiết TP.HCM: 33°C, Nắng nóng, Có mây."
    elif "đà nẵng" in loc_lower or "da nang" in loc_lower:
        return "Thời tiết Đà Nẵng: 30°C, Gió nhẹ, Mát mẻ."
    else:
        return f"LỖI: Không tìm thấy dữ liệu thời tiết cho địa điểm '{location}'."


def search_flights(origin: str, destination: str) -> str:
    """
    Tra cứu chuyến bay giữa hai địa điểm.
    
    Args:
        origin (str): Nơi đi (Ví dụ: 'TP.HCM')
        destination (str): Nơi đến (Ví dụ: 'Hà Nội')
        
    Returns:
        str: Danh sách chuyến bay khả dụng và giá vé
    """
    return (
        f"Chuyến bay từ {origin} -> {destination} ngày mai:\n"
        f"1. VN123 (08:00) - Giá: 1,500,000 VNĐ (Còn vé)\n"
        f"2. VJ456 (14:30) - Giá: 1,200,000 VNĐ (Còn vé)"
    )


# Danh sách tool cho đề tài nhà trọ/căn hộ để Agent sử dụng.
AVAILABLE_TOOLS = {
    "search_rentals": search_rentals,
    "get_listing_details": get_listing_details,
    "get_available_slots": get_available_slots,
    "book_viewing": book_viewing,
}
