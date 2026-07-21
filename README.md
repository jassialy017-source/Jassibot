# JASSI PREMIUM BOT

A legal Telegram shop/subscription bot with:

- Free and Premium dashboard
- 7, 30 and 90-day plans
- UPI QR/payment instructions
- Payment screenshot submission
- Admin Approve/Reject buttons
- Automatic subscription expiry
- Premium tools lock
- User profile and plan status
- Support messages sent to admin
- Admin statistics and broadcast
- SQLite database

## Setup

1. Create a bot using Telegram's official `@BotFather`.
2. Copy `.env.example` to `.env`.
3. Put your bot token and numeric Telegram user ID in `.env`.
4. Add your own payment QR image as `payment_qr.jpg`.
5. Install Python 3.10 or newer.
6. Run:

```bash
pip install -r requirements.txt
python bot.py
```

## Commands

User:
- `/start`
- `/status`
- `/support`
- `/cancel`

Admin:
- `/admin`
- `/stats`
- `/broadcast your message`

## Important

Only sell legal products/services that you own or are authorized to distribute.
Never treat a screenshot alone as final proof of payment. Verify the payment in your bank/UPI app before approving.
