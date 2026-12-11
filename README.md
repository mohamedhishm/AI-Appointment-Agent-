# AI Appointment Booking Agent

An AI-powered appointment booking system that allows customers to book, reschedule, cancel, and manage appointments through natural-language conversations.

Instead of navigating multiple forms or contacting customer service, users can simply tell the AI agent what they need. The agent understands the request, collects the required information, checks appointment availability, and interacts with the backend to complete the requested action.

## Project Overview

The **AI Appointment Booking Agent** is designed for businesses and service centers that need an easier way to manage customer appointments.

For example, a customer can say:

> "I want to book an appointment tomorrow at 3 PM."

The AI agent understands the request, identifies the required service and appointment time, checks whether the slot is available, and proceeds with the booking.

If the requested time is unavailable, the system suggests alternative available slots.

The project focuses on building a practical AI agent that can perform real actions through backend tools, rather than simply responding to user messages like a traditional chatbot.

## Main Features

- **Natural Language Understanding:** Understands appointment requests written in everyday language.
- **Appointment Booking:** Creates appointments after collecting the required information and confirming availability.
- **Availability Checking:** Checks available dates and time slots.
- **Conflict Detection:** Prevents overlapping appointments.
- **Rescheduling:** Allows customers to change existing appointments.
- **Cancellation:** Allows customers to cancel existing appointments.
- **Alternative Suggestions:** Suggests other available time slots when the requested time is unavailable.
- **Conversation Memory:** Maintains relevant conversation context and retrieves customer preferences and booking history.
- **Appointment Dashboard:** Displays and manages appointment information through a user-friendly interface.

## How It Works

1. The customer sends a message through the frontend.
2. The AI agent understands the customer's intent and extracts relevant information.
3. If required information is missing, the agent asks follow-up questions.
4. The AI agent selects the appropriate backend tool.
5. The backend validates the request and checks business rules and availability.
6. The database stores or updates the appointment.
7. The result is returned to the AI agent and displayed to the customer.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| LLM API | Natural-language understanding and reasoning |
| Function Calling / Tools | Allows the agent to perform actions |
| FastAPI | Backend API and business logic |
| SQLite | Database and persistent storage |
| Streamlit | Frontend and interactive dashboard |
| Pydantic | Data validation |
| Pytest | Testing |

## Project Structure

```text
AI-Appointment-Agent/
│
├── agent/          # AI agent, intent understanding, tools, and memory
├── backend/        # API endpoints and appointment business logic
├── database/       # Database models, repositories, and sample data
├── frontend/       # Streamlit chat interface and dashboard
├── tests/          # Project tests
├── docs/           # API and database documentation
│
├── .env.example    # Example environment variables
├── .gitignore      # Files excluded from Git
├── requirements.txt
└── README.md
```

## Team Responsibilities

| Team Member | Responsibility |
|---|---|
| Ali | AI Agent Engineering |
| Jody | Database and Persistent Memory |
| Karim | Backend Development |
| Mohamed Hisham | Frontend Development |

Each team member is responsible for developing and testing their assigned module.

## Getting Started

### 1. Clone the Repository

```bash
git clone https://github.com/mohamedhishm/AI-Appointment-Agent-.git
cd AI-Appointment-Agent-
```

### 2. Create a Virtual Environment

```bash
python -m venv venv
```

Activate it on Windows:

```powershell
.\venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a `.env` file based on `.env.example` and add the required API keys and configuration values.

**Important:** Never commit your `.env` file or expose API keys and secrets on GitHub.

### 5. Run the Application

The application entry points and run instructions will be added as the backend, AI agent, and frontend modules are implemented.

## Development Workflow

The team uses Git and GitHub for collaborative development.

- `main`: Stable project version.
- Each team member works on a separate feature branch.
- Changes should be tested before being merged into `main`.
- Pull Requests should be used to review and merge completed features.

### Feature Branches

```text
feature/ai-agent
feature/database-memory
feature/booking-backend
feature/frontend-ui
```

## Testing

The project will include tests for:

- Successful appointment booking.
- Unavailable appointment slots.
- Overlapping appointment conflicts.
- Missing or invalid booking information.
- Appointment rescheduling and cancellation.
- Retrieving customer booking history.
- AI agent intent recognition and tool selection.

## Project Goal

To develop a practical AI-powered appointment management agent that combines natural-language interaction, intelligent decision-making, backend tools, and persistent data storage to simplify appointment management for both customers and businesses.

---

**Project Status:** In Development