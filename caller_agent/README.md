# Exotel Caller Agent Setup Guide
---

## 1. Start the FastAPI Server

```bash
python main.py
```
- The server will start on http://localhost:8000

## 2. Expose Server with ngrok

- In a new terminal:
```bash
ngrok http 8000
```
- You'll get output like:
- Forwarding    https://abc123.ngrok.io -> http://localhost:8000
- Copy this HTTPS URL - this is your public webhook URL.

## 3. Update BASE_URL

- Update your environment variable:
- bashexport BASE_URL="https://abc123.ngrok.io"
- Or restart your FastAPI server with the correct BASE_URL.

---

## ⚙️ Exotel Configuration


### 1. Log into Exotel Dashboard
Go to your Exotel Dashboard
### 2. Configure Voice Settings

- Navigate to Voice > Numbers
- Select your Exotel number
- Set Answer URL to: https://your-ngrok-url.ngrok.io/webhook/call
- Set HTTP Method to POST
- Save the configuration

---

## Testing
### 1. Test the Server
Visit http://localhost:8000 - {"message": "Exotel Caller Agent is running!", "status": "healthy"}


### 2. Test with Phone Call

- Call your Exotel number
- You should hear: "Hello! I'm your AI assistant..."
- Speak your question after the beep
- The AI should respond with generated speech
- Press 1 to ask another question or hang up to end