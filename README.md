# 🧠 DocuMind – AI-Powered Document Q&A Engine

DocuMind is a full-stack AI application that allows users to upload PDF documents and ask questions about them in natural language.
It uses a **Retrieval-Augmented Generation (RAG)** pipeline combined with a **local LLM (Ollama + Phi-3)** to provide accurate, context-based answers — without relying on paid APIs.

---

## Live website :- https://docu-mind-rag-based-document-q-a-engine-371nybwer.vercel.app/upload

## 🚀 Features

* 📄 Upload and process PDF documents
* 💬 Ask questions in natural language
* 🧠 Context-aware answers using RAG
* ⚡ Fully local AI (no API cost, no quota limits)
* 🔍 Semantic search using vector embeddings
* 🧩 Clean UI with real-time responses

---
## Preview :- 
<img width="1919" height="877" alt="image" src="https://github.com/user-attachments/assets/bbb7ba7f-63ac-43ff-8798-4970f9a88a4a" />
<img width="1919" height="888" alt="image" src="https://github.com/user-attachments/assets/72305b57-ca82-4aaf-b279-3b920b579911" />
<img width="1531" height="867" alt="Screenshot 2026-03-27 000045" src="https://github.com/user-attachments/assets/f601ad06-d2c8-4b2e-afec-99a2d85ea718" />

---
## 🏗️ Tech Stack

### 🔹 Backend

* Python
* FastAPI
* LangChain
* FAISS (Vector Database)
* Ollama (Phi-3 local LLM)

### 🔹 Frontend

* HTML / CSS / JavaScript (or React if used)

---

## 🧠 How It Works

1. User uploads a PDF
2. Document is split into chunks
3. Chunks are converted into embeddings
4. Stored in vector database (FAISS)
5. User asks a question
6. Relevant chunks are retrieved
7. Local LLM (Phi-3 via Ollama) generates answer based on context

---

## ⚙️ Installation & Setup

### 🔹 1. Clone the repository

```bash
git clone https://github.com/Shreyans-704/DocuMind---RAG-based-Document-Q-A-Engine.git
cd DocuMind---RAG-based-Document-Q-A-Engine
```

---

### 🔹 2. Setup Backend

```bash
cd backend
pip install -r requirements.txt
```

---

### 🔹 3. Install Ollama & Run Model

Install Ollama from: https://ollama.com

Then run:

```bash
ollama pull phi3
ollama run phi3
```

---

### 🔹 4. Start Backend Server

```bash
python main.py
```

---

### 🔹 5. Run Frontend

Open the `frontend` folder and launch the UI (or run React app if applicable).

---

## 📸 Screenshots

(Add screenshots here — your UI, chat, etc.)

---

## 💡 Key Highlights

* Eliminates dependency on external AI APIs
* Designed for **low-cost, offline AI applications**
* Demonstrates real-world **RAG architecture**
* Optimized for performance using limited context (top-k retrieval)

---

## 🚀 Future Improvements

* 🔄 Chat memory (multi-turn conversations)
* 📌 Source citations (page-level references)
* ⚡ Streaming responses (real-time typing effect)
* ☁️ Hybrid deployment (local + cloud fallback)

---

## 👨‍💻 Author

**Shreyans**
B.Tech IT Student @ NIT Jalandhar

---

## ⭐ If you like this project

Give it a ⭐ on GitHub and feel free to contribute!
