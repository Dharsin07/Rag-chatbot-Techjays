# 🧠 RAG Chatbot (Django + LangChain)

A **multi-user, streaming AI chatbot** built with **Django, LangChain, and modern LLM providers**, featuring:

- ChatGPT-style UI with streaming responses
- Per-user chat history & settings
- Retrieval-Augmented Generation (RAG)
- Multi-provider support (Groq, OpenAI, Google Gemini, Ollama)
- Per-user knowledge bases with source attribution
- No forced re-embedding when switching LLM providers
- Docker ready

> **Attribution:** Based on the open-source [`sbkocoglu/rag-chatbot`](https://github.com/sbkocoglu/rag-chatbot) project (GPL-3.0 license).

<img src="imgs/Sample1.png" alt="sample1" width="400"/> <img src="imgs/Sample2.png" alt="sample2" width="400"/>
<img src="imgs/Sample3.png" alt="sample3" width="400"/> <img src="imgs/Sample4.png" alt="sample4" width="400"/>
 
---

## ✨ Features

### 💬 Chat
- Streaming responses (SSE)
- Stop / Abort generation
- Persistent chat history
- Rename & delete chat threads
- Per-chat context

### 🔌 LLM Providers
- Groq (default: `openai/gpt-oss-120b`)
- OpenAI (GPT-4o, GPT-4o-mini, etc.)
- Google Gemini
- Ollama (local, offline)
- Switch providers without breaking existing chats or knowledge

### 📚 Retrieval-Augmented Generation (RAG)
- Upload documents (PDF, TXT, MD)
- Per-user knowledge bases
- Source citations in responses
- Knowledge persists across provider switches
- Multiple embedding backends supported internally

### 🧩 Knowledge Management
- View uploaded documents
- Delete individual files
- Clear knowledge base
- Automatic re-indexing per backend

### 🔐 Authentication & Settings
- Django auth (multi-user)
- Per-user API keys (encrypted)
- Provider-specific configuration
- CSRF-protected API endpoints

---

## 🏗️ Architecture Overview

**Frontend**
- Vanilla JS (no framework)
- ChatGPT-style UI
- Server-Sent Events (SSE) for streaming

**Backend**
- Django (session-based auth)
- LangChain for LLM + RAG
- ChromaDB for vector storage
- Per-user, per-backend vector collections

**Key Design Choices**
- Chat provider and embedding backend are decoupled
- Knowledge is not re-embedded when switching LLM providers
- Multiple vector collections prevent embedding dimension conflicts

---

## 🧪 Supported Providers

| Provider | Chat | Embeddings | Notes |
|--------|------|------------|------|
| Groq (Default) | ✅ | — | Fast chat inference (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`) |
| HuggingFace (Default) | — | ✅ | Local CPU embeddings (`sentence-transformers/all-MiniLM-L6-v2`) |
| OpenAI | ✅ | ✅ | Uses `text-embedding-3-small` |
| Google | ✅ | ✅ | Uses `text-embedding-004` |
| Ollama | ✅ | ✅ | Uses `nomic-embed-text` |

> Embedding models are **fixed in the backend** for simplicity and cost safety.

---

## Environment Variables

Copy `.env.example` to `.env` in the repository root and fill in your own values (never commit `.env`):

| Variable | Required | Description |
|----------|----------|-------------|
| `DEBUG` | Optional | Set to `1` for local development, `0` for production |
| `DJANGO_SECRET_KEY` | Recommended | Django secret key |
| `DJANGO_ALLOWED_HOSTS` | Optional | Comma-separated hosts (default: `localhost,127.0.0.1`) |
| `RAGCHATBOT_FERNET_KEY` | Yes | Fernet key used to encrypt API keys stored in the database |
| `GROQ_API_KEY` | For Groq | Groq API key (can also be added in the Settings UI) |
| `OPENAI_API_KEY` | Optional | OpenAI API key (can also be added in the Settings UI) |
| `GOOGLE_API_KEY` | Optional | Google Gemini API key (can also be added in the Settings UI) |
| `OLLAMA_BASE_URL` | Optional | Ollama server URL (default: `http://localhost:11434`) |
| `EMBEDDING_BACKEND` | Optional | Default embedding backend (`huggingface`, `openai`, `google`, `ollama`) |
| `EMBEDDING_MODEL` | Optional | Default embedding model (default: `sentence-transformers/all-MiniLM-L6-v2`) |
| `DJANGO_SUPERUSER_USERNAME` | Optional | Admin username for initial setup |
| `DJANGO_SUPERUSER_EMAIL` | Optional | Admin email for initial setup |
| `DJANGO_SUPERUSER_PASSWORD` | Optional | Admin password for initial setup |

Generate a valid Fernet key with:
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

---

## Run with Docker (fastest)

```bash
git clone https://github.com/Dharsin07/Rag-chatbot-Techjays.git
cd Rag-chatbot-Techjays
cp .env.example .env  # edit with your values
docker compose up --build
```

Open http://127.0.0.1:8000/
(Optional) Create an admin user:
```bash
docker compose exec web python manage.py createsuperuser
```


## Install from source

### 1️⃣ Clone the repository
```bash
git clone https://github.com/Dharsin07/Rag-chatbot-Techjays.git
cd Rag-chatbot-Techjays
```

### 2️⃣ Create virtual environment
```bash
python -m venv rag-chatbot-env
source rag-chatbot-env/bin/activate  # Windows: rag-chatbot-env\Scripts\activate
```

### 3️⃣ Install dependencies
```bash
pip install -r requirements.txt
```

### 4️⃣ Configure environment variables
```bash
cp .env.example .env  # Windows: copy .env.example .env
# Edit .env with your RAGCHATBOT_FERNET_KEY and GROQ_API_KEY (or configure keys in Settings)
```

### 5️⃣ Run migrations
```bash
cd source/djangoserver
python manage.py migrate
```

### 6️⃣ Create a superuser (optional)
```bash
python manage.py createsuperuser
```

### 7️⃣ Run the server
```bash
python manage.py runserver
```
Open:
👉 http://127.0.0.1:8000/

---

### ⚙️ Ollama Setup (Optional)

If you want to use Ollama:

```bash
ollama serve
ollama pull llama3.1
ollama pull nomic-embed-text
```

Set provider to Ollama in Settings.

---
### 🔒 Security Notes

API keys are encrypted at rest

API keys are never returned in full via the API

CSRF protection enabled

Knowledge bases are isolated per user

This project is intended for local or trusted deployments.
Additional hardening is recommended for public hosting.

### 🛠️ Roadmap (Planned / Optional)

- Chat export (Markdown / JSON)
- Background indexing jobs
- Source preview & PDF page jumping
- User quotas & rate limiting
- ASGI + WebSocket streaming (optional)

### 🤝 Contributing

Pull requests are welcome.
If you’re adding a new provider or feature, please keep:

- Provider logic isolated
- No forced re-embedding behavior
- Backward compatibility for existing users

### 📄 License & Attribution

GPL-3.0 license — see [LICENSE](LICENSE).

Originally cloned from [sbkocoglu/rag-chatbot](https://github.com/sbkocoglu/rag-chatbot). 

## FAQ
### Using Ollama with Docker

If you run this project with Docker and Ollama is installed on your **host machine**,  
you must use the following base URL in Settings:
```bash
http://host.docker.internal:11434
```

**Why?**  
When running inside Docker, `localhost` refers to the container itself, not your host OS.

This works out of the box on:
- macOS (Docker Desktop)
- Windows (Docker Desktop)

On Linux, add the following to `docker-compose.yml`:
```yaml
extra_hosts:
  - "host.docker.internal:host-gateway"
```