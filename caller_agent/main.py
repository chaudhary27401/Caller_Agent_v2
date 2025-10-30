import os
import uuid
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import Response, FileResponse
from fastapi.staticfiles import StaticFiles
from langchain_community.chat_models import ChatOpenAI
from langchain.schema import HumanMessage
import speech_recognition as sr
from gtts import gTTS
import requests
from pydub import AudioSegment
import uvicorn

# Initialize FastAPI app
app = FastAPI(title="Exotel Caller Agent", version="1.0.0")

# Configuration
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")  

# Create static directory for serving audio files
STATIC_DIR = Path("static")
STATIC_DIR.mkdir(exist_ok=True)

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Initialize Groq LLM
llm = ChatOpenAI(
    base_url="https://api.groq.com/openai/v1",
    api_key=GROQ_API_KEY,
    model="llama-3.1-8b-instant",
    temperature=0,
)

# Initialize speech recognizer
recognizer = sr.Recognizer()

def download_audio(url: str) -> str:
    """Download audio file from URL and return local path."""
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        
        # Create temporary file
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
        temp_file.write(response.content)
        temp_file.close()
        
        return temp_file.name
    except Exception as e:
        print(f"Error downloading audio: {e}")
        raise HTTPException(status_code=400, detail=f"Failed to download audio: {str(e)}")

def convert_audio_to_wav(input_path: str) -> str:
    """Convert audio file to WAV format for speech recognition."""
    try:
        # Load audio file
        audio = AudioSegment.from_file(input_path)
        
        # Convert to WAV with appropriate settings for speech recognition
        audio = audio.set_frame_rate(16000).set_channels(1)
        
        # Save as WAV
        output_path = input_path.replace(input_path.split('.')[-1], 'wav')
        audio.export(output_path, format="wav")
        
        return output_path
    except Exception as e:
        print(f"Error converting audio: {e}")
        raise HTTPException(status_code=400, detail=f"Failed to convert audio: {str(e)}")

def transcribe_audio(audio_path: str) -> str:
    """Transcribe audio file to text using speech recognition."""
    try:
        # Convert to WAV if not already
        if not audio_path.endswith('.wav'):
            audio_path = convert_audio_to_wav(audio_path)
        
        # Load audio file
        with sr.AudioFile(audio_path) as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.5)
            # Record the audio
            audio_data = recognizer.record(source)
        
        # Recognize speech using Google's free service
        text = recognizer.recognize_google(audio_data)
        print(f"Transcribed text: {text}")
        return text
        
    except sr.UnknownValueError:
        return "Sorry, I couldn't understand what you said."
    except sr.RequestError as e:
        print(f"Speech recognition error: {e}")
        return "Sorry, there was an error processing your speech."
    except Exception as e:
        print(f"Transcription error: {e}")
        return "Sorry, I couldn't process your audio."

def generate_ai_response(user_input: str) -> str:
    """Generate AI response."""
    try:
        # Create a more conversational prompt
        system_prompt = """You are a helpful AI assistant answering phone calls. 
        Keep your responses concise, friendly, and conversational (under 100 words). 
        Speak naturally as if you're having a phone conversation."""
        
        messages = [
            HumanMessage(content=f"{system_prompt}\n\nUser said: {user_input}")
        ]
        
        response = llm(messages)
        ai_response = response.content.strip()
        print(f"AI Response: {ai_response}")
        return ai_response
        
    except Exception as e:
        print(f"Error generating AI response: {e}")
        return "I'm sorry, I'm having trouble processing your request right now."

def text_to_speech(text: str) -> str:
    """Convert text to speech and return the file path."""
    try:
        # Generate unique filename
        filename = f"response_{uuid.uuid4().hex}.mp3"
        file_path = STATIC_DIR / filename
        
        # Generate speech
        tts = gTTS(text=text, lang='en', slow=False)
        tts.save(str(file_path))
        
        # Return the public URL
        public_url = f"{BASE_URL}/static/{filename}"
        print(f"Generated audio: {public_url}")
        return public_url
        
    except Exception as e:
        print(f"Error generating speech: {e}")
        # Return a fallback URL or handle error
        raise HTTPException(status_code=500, detail=f"Failed to generate speech: {str(e)}")

@app.get("/")
async def root():
    """Health check endpoint."""
    return {"message": "Exotel Caller Agent is running!", "status": "healthy"}

@app.post("/webhook/call")
async def handle_call(
    request: Request,
    CallSid: Optional[str] = Form(None),
    From: Optional[str] = Form(None),
    To: Optional[str] = Form(None),
    CallStatus: Optional[str] = Form(None),
    RecordingUrl: Optional[str] = Form(None),
    digits: Optional[str] = Form(None)
):
    """
    Handle incoming call from Exotel.
    This endpoint processes the call and returns appropriate XML response.
    """
    try:
        print(f"Received call - CallSid: {CallSid}, From: {From}, Status: {CallStatus}")
        
        # If it's an initial call (no recording yet), ask user to speak
        if not RecordingUrl:
            xml_response = '''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Hello! I'm your AI assistant. Please speak your question after the beep, and I'll help you.</Say>
    <Record maxLength="50" finishOnKey="#" action="/webhook/process-recording" method="POST"/>
</Response>'''
            return Response(content=xml_response, media_type="application/xml")
        
        # This shouldn't normally be reached in the initial call flow
        return Response(content='<?xml version="1.0" encoding="UTF-8"?><Response><Say>Thank you for calling!</Say></Response>', 
                       media_type="application/xml")
        
    except Exception as e:
        print(f"Error handling call: {e}")
        error_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>I'm sorry, there was an error processing your call. Please try again later.</Say>
</Response>'''
        return Response(content=error_xml, media_type="application/xml")

@app.post("/webhook/process-recording")
async def process_recording(
    request: Request,
    CallSid: Optional[str] = Form(None),
    RecordingUrl: Optional[str] = Form(None),
    RecordingDuration: Optional[str] = Form(None)
):
    """
    Process the recorded audio from the user.
    This endpoint transcribes the audio, generates AI response, and returns XML with audio playback.
    """
    try:
        print(f"Processing recording - CallSid: {CallSid}, RecordingUrl: {RecordingUrl}")
        
        if not RecordingUrl:
            error_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Sorry, I didn't receive any audio. Please try again.</Say>
</Response>'''
            return Response(content=error_xml, media_type="application/xml")
        
        # Download and transcribe the audio
        print("Downloading audio...")
        audio_path = download_audio(RecordingUrl)
        
        print("Transcribing audio...")
        user_text = transcribe_audio(audio_path)
        
        # Clean up temporary audio file
        try:
            os.unlink(audio_path)
            # Also clean up converted WAV file if it exists
            wav_path = audio_path.replace(audio_path.split('.')[-1], 'wav')
            if os.path.exists(wav_path):
                os.unlink(wav_path)
        except:
            pass
        
        # Generate AI response
        print("Generating AI response...")
        ai_response = generate_ai_response(user_text)
        
        # Convert AI response to speech
        print("Converting to speech...")
        audio_url = text_to_speech(ai_response)
        
        # Return XML response with audio playback
        xml_response = f'''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Play>{audio_url}</Play>
    <Say>Would you like to ask another question? Press 1 to continue or hang up to end the call.</Say>
    <Gather numDigits="1" action="/webhook/continue" method="POST" timeout="10">
    </Gather>
    <Say>Thank you for calling! Goodbye!</Say>
</Response>'''
        
        return Response(content=xml_response, media_type="application/xml")
        
    except Exception as e:
        print(f"Error processing recording: {e}")
        error_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>I'm sorry, I had trouble processing your message. Please try speaking again.</Say>
    <Record maxLength="30" finishOnKey="#" action="/webhook/process-recording" method="POST"/>
</Response>'''
        return Response(content=error_xml, media_type="application/xml")

@app.post("/webhook/continue")
async def continue_call(
    request: Request,
    CallSid: Optional[str] = Form(None),
    Digits: Optional[str] = Form(None)
):
    """
    Handle user's choice to continue or end the call.
    """
    try:
        print(f"Continue call - CallSid: {CallSid}, Digits: {Digits}")
        
        if Digits == "1":
            # User wants to continue - ask for another question
            xml_response = '''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Great! Please speak your next question after the beep.</Say>
    <Record maxLength="30" finishOnKey="#" action="/webhook/process-recording" method="POST"/>
</Response>'''
        else:
            # User wants to end or timeout occurred
            xml_response = '''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Thank you for using our AI assistant! Have a great day!</Say>
</Response>'''
        
        return Response(content=xml_response, media_type="application/xml")
        
    except Exception as e:
        print(f"Error in continue call: {e}")
        xml_response = '''<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Say>Thank you for calling! Goodbye!</Say>
</Response>'''
        return Response(content=xml_response, media_type="application/xml")
    

if __name__ == "__main__":
    # Ensure static directory exists
    STATIC_DIR.mkdir(exist_ok=True)
    
    print("Starting Exotel Caller Agent...")
    print(f"Static files will be served from: {STATIC_DIR}")
    
    # Run the server
    uvicorn.run(
        "main:app", 
        host="0.0.0.0", 
        port=8000, 
        reload=True,
        log_level="info"
    )