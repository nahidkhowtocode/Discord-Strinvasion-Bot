# Bot Xu Đế Chế

## Cài đặt (Python 3.10+)
1. Vào https://discord.com/developers/applications → New Application → Bot → Reset Token, copy token.
2. OAuth2 → URL Generator: chọn scope `bot` và `applications.commands`; quyền View Channels, Send Messages, Embed Links, Manage Roles. Mở link để mời bot.
3. Đổi tên `env.example` thành `.env`, dán token vào.
4. Chạy: `pip install -r requirements.txt` rồi `python bot.py`

**Bắt buộc:** trong Developer Portal → Bot → bật **Server Members Intent**. Muốn bán role: kéo role của bot **cao hơn** role cần bán.

## Lệnh thành viên
`/diemdanh` `/nhiemvu` `/sodu` `/chuyen` `/bxh` `/shop` `/mua` `/tuido` `/ticket` `/duangua` `/coquay` `/poker` `/the`

## Lệnh quản trị (quyền Manage Server)
- `/quanlyshop them | sua | xoa`: số lượng -1 là không giới hạn
- `/caidat nhiemvu | chuoi | xem`
- `/caidat ticket kenh vaitro`: chọn kênh nhận ticket (bắt buộc) và vai trò xử lý
- `/xulyticket`: xác nhận/hủy ticket, kèm lý do (dành cho quản lý)
- `/caidat cuoc`: mức cược tối thiểu và tối đa (mặc định 10 đến 10.000)
- `/thuong`: cộng hoặc trừ xu cho một thành viên hoặc cả vai trò

## Mặc định
Đăng nhập 100 xu (+10 mỗi ngày liên tiếp, tối đa 7 ngày) · Chat 20 tin: 150 · Voice 30 phút: 200 · Đủ cả 3: 100

Dữ liệu nằm trong `xu_de_che.db`, hãy sao lưu file này.
