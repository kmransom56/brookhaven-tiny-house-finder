import smtplib
import os
import ssl
from email.message import EmailMessage
from dotenv import load_dotenv

load_dotenv("/home/keith/brookhaven-tiny-house-finder/.env")

# Note: You need to set these in your .env file or environment
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 465))
SENDER_EMAIL = os.getenv("SENDER_EMAIL")
SENDER_PASSWORD = os.getenv("SENDER_PASSWORD") # App password if using Gmail

def send_va_inquiry():
    if not SENDER_EMAIL or not SENDER_PASSWORD:
        print("Error: SENDER_EMAIL and SENDER_PASSWORD must be set in .env")
        return False
        
    with open("/home/keith/brookhaven-tiny-house-finder/docs/va_financing_inquiry.md", "r") as f:
        body_content = f.read()

    msg = EmailMessage()
    msg.set_content(body_content)
    msg['Subject'] = "VA Construction-to-Permanent Loan Inquiry: 4-Unit Micro-Community"
    msg['From'] = SENDER_EMAIL
    # Add your target lenders here
    # Lenders known to offer VA One-Time Close (OTC) Construction Loans in GA:
    # - Security America Mortgage
    # - eLEND (American Financial Resources)
    # - AFN (American Financial Network)
    # - Movement Mortgage
    msg['To'] = "construction@securityamericamortgage.com, va-otc@elend.com, homeloans@navyfederal.org" 

    context = ssl.create_default_context()
    
    try:
        print(f"Connecting to {SMTP_SERVER}:{SMTP_PORT}...")
        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT, context=context) as server:
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            print("Successfully authenticated.")
            
            # Send the email!
            server.send_message(msg)
            print(f"Sent successfully to {msg['To']}")
            return True
            
    except Exception as e:
        print(f"Failed to send email: {e}")
        return False

if __name__ == "__main__":
    send_va_inquiry()