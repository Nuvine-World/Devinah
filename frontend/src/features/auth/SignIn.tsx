import { useState } from "react";
import type { FormEvent } from "react";
import { api } from "../../lib/http.ts";
import { navigate } from "../../lib/route.ts";
import type { Session } from "../../types/api.ts";

export function SignIn({ session, onSignedIn }: { session: Session; onSignedIn: (username: string) => void }) {
  const [registering, setRegistering] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (registering) {
        await api("/api/auth/register", { method: "POST", json: { email: email.trim() } });
        navigate({ view: "waitlist" });
        return;
      }
      const result = await api<{ username: string }>("/api/auth/login", {
        method: "POST", json: { username: username.trim(), password },
      });
      onSignedIn(result.username);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : registering ? "Could not join the waitlist." : "Could not sign in.");
    } finally {
      setBusy(false);
    }
  }

  return <main className="signin">
    <section className="signin-form">
      <div className="wordmark"><strong>Devinah</strong><span>Reading room for research papers</span></div>
      <form onSubmit={submit}>
        <h1 style={{ fontSize: 20 }}>{registering ? "Create an account" : "Sign in"}</h1>
        {registering ? <>
          <p className="muted">Enter your email to join the waitlist for an account.</p>
          <label>Email
            <input type="email" autoComplete="email" value={email} required maxLength={254}
              onChange={(event) => setEmail(event.target.value)} />
          </label>
        </> : <>
          <label>Username
            <input type="text" autoComplete="username" value={username} required maxLength={40}
              onChange={(event) => setUsername(event.target.value)} />
          </label>
          <label>Password
            <input type="password" autoComplete="current-password" value={password} required maxLength={256}
              onChange={(event) => setPassword(event.target.value)} />
          </label>
        </>}
        {error && <p className="error" role="alert">{error}</p>}
        <div><button className="primary" type="submit" disabled={busy}>{busy ? "One moment…" : registering ? "Join waitlist" : "Sign in"}</button></div>
      </form>
      {session.allow_waitlist && <p className="switch">
        {registering ? "Already have an account? " : "New here? "}
        <button className="link" disabled={busy} onClick={() => { setRegistering(!registering); setPassword(""); setError(""); }}>
          {registering ? "Sign in" : "Create an account"}
        </button>
      </p>}
    </section>
    <aside className="signin-aside">
      <p>Your library is private to your account. Search, structure, glossaries and reproducibility checks
        run with ordinary Python NLP. A language model is optional.</p>
      <ul>
        <li><b>Every answer points to a page.</b> If the paper doesn’t say, Devinah says so.</li>
        <li><b>Reproducibility audit.</b> Datasets, architecture, preprocessing, hyperparameters and
          evaluation, each marked verified, ambiguous, contradictory or not found.</li>
        <li><b>Compare papers</b> from evidence gathered separately for each one.</li>
      </ul>
    </aside>
  </main>;
}

export function WaitlistConfirmation() {
  return <main className="signin">
    <section className="signin-form">
      <div className="wordmark"><strong>Devinah</strong></div>
      <div className="waitlist-confirmation">
        <h1>You’re on the waitlist</h1>
        <p className="muted">We’ve saved your email for early access to Devinah.</p>
        <a href="#/library">Back to sign in</a>
      </div>
    </section>
  </main>;
}
