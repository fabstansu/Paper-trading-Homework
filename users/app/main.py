from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import Base, engine, get_session
from app.models import User
from app.schemas import UserIn, UserOut

from app.market_data import ensure_no_watchlist # funzioni create per verificare che NON ci siano.. 
from app.portfolio import ensure_no_portfolio   #portafogli o watchlist associati all'utente prima di eliminarlo

Base.metadata.create_all(engine) #crea le tabelle nel database se non esistono già

app = FastAPI(title="users")

#mi fornisce lo status del servizio: solo se è attivo o meno, senza fare altre operazioni
@app.get("/health")
def health():
    return {"status": "ok"}

#crea un utente, se l'utente esiste già ritorna un errore 409
@app.post("/users", response_model=UserOut, status_code=201)
def create_user(data: UserIn, session: Session = Depends(get_session)):
    user = User(email=data.email.lower())
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="user already registered")
    session.refresh(user)
    return user

#ritorna la lista di tutti gli utenti registrati, ordinati per data di creazione
@app.get("/users", response_model=list[UserOut])
def list_users(session: Session = Depends(get_session)):
    return session.scalars(select(User).order_by(User.created_at)).all()

#ritorna un utente dato l'email, se l'utente non esiste ritorna un errore 404
@app.get("/users/{email}", response_model=UserOut)
def get_user(email: str, session: Session = Depends(get_session)):
    user = session.get(User, email.lower())
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    return user

#elimina un utente dato l'email, se l'utente non esiste ritorna un errore 404
@app.delete("/users/{email}", status_code=204)
def delete_user(email: str, session: Session = Depends(get_session)):
    user = session.get(User, email.lower())
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    session.close() #chiudo la sessione prima di fare le chiamate ai microservizi esterni, per evitare deadlock
    ensure_no_watchlist(email) #verifica che l'utente non abbia titoli in watchlist prima di cancellarlo
    ensure_no_portfolio(email) #verifica che l'utente non abbia un portafoglio aperto prima di cancellarlo

    user = session.get(User, email.lower()) #la riapro per eliminare l'utente, dopo aver verificato che non ci siano vincoli esterni!
    
    if user is None:    #rifacciamo il controllo in caso di due chiamate simultanee, 
                        # per evitare di provare ad eliminare un utente che è stato già cancellato da un'altra richiesta precedente
        raise HTTPException(status_code=404, detail="user not found")
    session.delete(user)
    session.commit()