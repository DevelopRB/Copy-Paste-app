import { FormEvent, useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { PasswordField } from "../components/PasswordField";
import { useAuth } from "../hooks/useAuth";

export function LoginPage() {
  const { user, login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState("");

  useEffect(() => {
    fetch("/health")
      .then((response) => response.json())
      .then((body: { version?: string }) => setVersion(body.version || ""))
      .catch(() => setVersion(""));
  }, []);

  if (user) return <Navigate to="/" replace />;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await login(username, password);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <section className="hidden bg-ink px-12 py-16 text-white lg:block">
        <div className="mb-10 grid h-10 w-10 place-items-center rounded-lg bg-pine font-bold">FT</div>
        <h1 className="max-w-md text-4xl font-semibold leading-tight">Proof of when a file reached a printer folder.</h1>
        <p className="mt-6 max-w-md text-slate-300">
          The monitoring agent records the moment it sees a file, the moment the copy finishes, and the computer that
          saw it. History is kept even if the file is later deleted or replaced.
        </p>
      </section>
      <section className="grid place-items-center px-6">
        <form onSubmit={submit} className="w-full max-w-sm">
          <h2 className="text-2xl font-semibold">Sign in</h2>
          <p className="mb-6 mt-1 text-sm text-slate-500">Operations and administrator accounts.</p>
          <label className="label" htmlFor="username">
            Username
          </label>
          <input id="username" className="field mb-4" value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
          <label className="label" htmlFor="password">
            Password
          </label>
          <div className="mb-4">
            <PasswordField id="password" value={password} onChange={setPassword} autoComplete="current-password" />
          </div>
          {error && <p className="mb-3 text-sm text-rose-700">{error}</p>}
          <button className="btn-primary w-full" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
          <p className="mt-4 text-center text-xs text-slate-500">Version {version || "…"}</p>
        </form>
      </section>
    </div>
  );
}
