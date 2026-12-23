from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routers import agent, auth, booking, hotels, payment, users

app = FastAPI(title="Concierge Backend")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(hotels.router)
app.include_router(booking.router)
app.include_router(payment.router)
app.include_router(users.router)
app.include_router(agent.router)

@app.get("/health")
@app.get("/")
def health_check():
    return {"status": "healthy", "version": "1.0.0", "message": "Arthik Concierge Backend is running"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=7860)
