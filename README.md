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
| Pandas | Tables and statistics in the frontend |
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
├── .streamlit/     # Streamlit theme and navigation configuration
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

---

# Frontend

The frontend is a complete Streamlit application with four sections: **Chat Assistant**, **Dashboard**, **Appointments**, and **Book an Appointment**.

It works on its own. In Mock Mode it needs no backend, no database and no API key.

## Frontend Architecture

The UI never sends HTTP requests itself. Every read and write goes through `frontend/api_client.py`, which has two interchangeable implementations:

- **Mock Mode** keeps appointments in `st.session_state` and uses realistic sample data.
- **API Mode** sends HTTP requests to the backend.

The UI code is the same in both modes. Only environment variables change.

| Layer | Files | Purpose |
|---|---|---|
| Entry point and navigation | `frontend/app.py`, `frontend/pages/` | Page configuration, sidebar navigation, routing |
| Screens | `frontend/chat_interface.py`, `frontend/dashboard.py`, `frontend/booking_components.py` | Chat, statistics, appointment management and booking form |
| Data access | `frontend/api_client.py` | All HTTP communication, validation, mock service, mock agent |
| Sample data | `frontend/services/mock_data.py` | Service catalogue and 18 consistent sample appointments |
| Shared state | `frontend/utils/session_state.py` | Appointments, chat history, customer profile, flash messages |
| Presentation | `frontend/styles.py`, `frontend/utils/helpers.py` | Beige and burgundy design system, cards, formatting |

### Frontend file structure

```text
frontend/
│
├── app.py                    # Entry point, sidebar navigation, page routing
├── chat_interface.py         # Chat Assistant screen
├── dashboard.py              # Dashboard with dynamic KPIs and charts
├── booking_components.py     # Appointments page and manual booking form
├── api_client.py             # API client, mock service and mock AI agent
├── styles.py                 # Global CSS (beige surfaces, burgundy accents)
│
├── pages/
│   ├── _bootstrap.py         # Shared setup for the standalone page scripts
│   ├── 1_Chat_Assistant.py
│   ├── 2_Dashboard.py
│   ├── 3_Appointments.py
│   └── 4_Book_Appointment.py
│
├── services/
│   └── mock_data.py          # Services and sample appointments
│
└── utils/
    ├── session_state.py      # Shared session data
    └── helpers.py            # Formatting and HTML building blocks

tests/
└── test_ui.py                # UI, mock service and API failure tests
```

The main entry point is `frontend/app.py`. The numbered files in `frontend/pages/` let a section run on its own; default Streamlit page navigation is turned off in `.streamlit/config.toml` because the app has its own sidebar.

## How Mock Mode works

- The service catalogue and 18 sample appointments are built in `frontend/services/mock_data.py`, relative to today's date.
- The appointment list lives in `st.session_state`, so every page shows the same data during the session.
- `api_client.py` validates booking data, detects overlapping appointments (using service duration), and returns alternative slots.
- The mock assistant reads the message for a service, a date and a time. It then books, reschedules, cancels or lists appointments for the customer profile shown in the chat sidebar.
- Dashboard numbers are always calculated from the current appointment list, never hardcoded.
- **Reset demo data** in the sidebar restores the sample data and restarts the conversation.

Booking changes made in the chat, the form, or the appointments page update the dashboard immediately.

## Getting Started

### 1. Open the project folder (PowerShell)

```powershell
cd "C:\Users\msi\OneDrive - Arab Academy for Science and Technology\Desktop\desktop\term7\C&S\12th project"
```

### 2. Create and activate a virtual environment

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks the activation script for this session:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

```powershell
Copy-Item .env.example .env
```

The defaults are correct for Mock Mode. Edit `.env` only when you connect a backend.

| Variable | Default | Purpose |
|---|---|---|
| `MOCK_MODE` | `true` | Use sample data and the mock agent. No backend needed. |
| `API_BASE_URL` | `http://localhost:8000` | Backend address, used when `MOCK_MODE=false`. |
| `API_TIMEOUT` | `10` | Request timeout in seconds. |

### 5. Run the application

```powershell
streamlit run frontend/app.py
```

Streamlit opens `http://localhost:8501`. If the browser does not open, use that address.

## Switching to API Mode

1. Set the backend address and turn Mock Mode off in `.env`:

   ```text
   API_BASE_URL=http://localhost:8000
   MOCK_MODE=false
   ```

2. Start the backend.
3. Restart the Streamlit app.

The UI does not change. Connection errors, timeouts, HTTP errors and invalid responses are caught in `api_client.py` and shown as short messages; no Python traceback reaches the customer. If the backend is not ready, set `MOCK_MODE=true` again.

## Expected backend API contracts

These are **proposals** to agree with Karim. Mock Mode follows them, so the UI is ready when the real endpoints exist. Endpoint paths are defined in one place: `ENDPOINTS` in `frontend/api_client.py`.

### Appointment object

```json
{
  "id": "APT-1019",
  "customer_name": "Sarah Johnson",
  "email": "sarah.johnson@example.com",
  "phone": "+20 100 234 5678",
  "service": "Haircut",
  "date": "2026-12-12",
  "time": "15:00",
  "duration": 45,
  "price": 25.0,
  "status": "Confirmed",
  "notes": "",
  "created_at": "2026-12-10T09:15"
}
```

- `date` uses ISO format `YYYY-MM-DD`.
- `time` uses 24-hour `HH:MM`.
- `status` is one of `Confirmed`, `Pending`, `Completed`, `Cancelled`.
- `duration` is in minutes.

### Operations

| Frontend function | Method and path | Request | Expected response |
|---|---|---|---|
| `send_chat_message()` | `POST /chat` | `{"message": "...", "history": [{"role": "...", "content": "..."}]}` | `{"reply": "...", "intent": "booking"}` |
| `get_appointments()` | `GET /appointments?status=&service=&date=` | none | list of appointments, or `{"appointments": [...]}` |
| `get_appointment()` | `GET /appointments/{id}` | none | appointment object |
| `create_appointment()` | `POST /appointments` | appointment fields (no id, status or timestamps) | created appointment |
| `update_appointment()` | `PATCH /appointments/{id}` | changed fields only | updated appointment |
| `cancel_appointment()` | `POST /appointments/{id}/cancel` | `{"reason": "..."}` | updated appointment with status `Cancelled` |
| `get_available_slots()` | `GET /availability?date=YYYY-MM-DD&service=Haircut&exclude_id=APT-1008` | none | `{"slots": ["09:00", "09:30"]}` or a list |
| `get_dashboard_statistics()` | `GET /dashboard/statistics` | none | the keys listed below |

### Status codes the UI understands

| Status | Meaning | UI behaviour |
|---|---|---|
| 400 | Invalid data | Show `detail`. Optional `fields` maps field names to messages. |
| 404 | Record not found | Clear "could not find that record" message |
| 409 | Slot taken | Show `detail` and offer `alternatives` as time buttons |
| 5xx | Backend problem | Short retry message |

### Dashboard statistics response

```json
{
  "total": 18,
  "upcoming": 6,
  "confirmed": 7,
  "cancelled": 3,
  "pending": 3,
  "completed": 5,
  "today": 3,
  "status_counts": {"Confirmed": 7, "Pending": 3, "Completed": 5, "Cancelled": 3},
  "recent": [],
  "upcoming_list": [],
  "available_slots_today": ["09:00", "09:30"],
  "available_slot_count": 2
}
```

`recent` and `upcoming_list` contain appointment objects. If the backend does not provide this endpoint, the frontend can calculate the statistics from `GET /appointments` instead; the function lives in one place.

### Still needed from Karim

1. Confirmation of the final endpoint paths and HTTP methods.
2. The exact JSON field names for appointments and statistics.
3. How the chat endpoint receives conversation history (full history or only the latest message).
4. The error body format for validation errors, especially `fields` and `alternatives`.
5. Whether `exclude_id` is supported for rescheduling, or whether the backend handles it differently.
6. Authentication, if the real service needs it.

## Running the tests

```powershell
python -m pytest tests/test_ui.py -v
```

The tests use Streamlit `AppTest` and direct calls to the mock service. They do not need a browser or a backend. They cover:

1. Application initialisation and shared data.
2. Every section rendering without an error.
3. Chat message submission and timestamps.
4. Mock agent intents: booking, availability, view, reschedule, cancel, services.
5. Appointment creation, cancellation and update.
6. Unavailable slot handling and alternative slots.
7. Empty appointment data and empty states.
8. API connection failure handling.
9. Form validation and a booking made through the UI.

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

## Project Goal

To develop a practical AI-powered appointment management agent that combines natural-language interaction, intelligent decision-making, backend tools, and persistent data storage to simplify appointment management for both customers and businesses.

---

**Project Status:** In Development. The frontend is complete and runs in Mock Mode.
