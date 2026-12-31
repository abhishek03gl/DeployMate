import { useState } from "react";
import { Activity, Eye, EyeOff } from "lucide-react";

export default function AuthScreen({ busy, error, onSubmit }) {
  const [register, setRegister] = useState(false);
  const [visible, setVisible] = useState(false);
  const [modeError, setModeError] = useState(false);
  const message = modeError === register ? error : "";

  function submit(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    form.elements.password.value = "";
    if (form.elements.invitation_code) form.elements.invitation_code.value = "";
    setModeError(register);
    onSubmit(register ? "register" : "login", values);
  }

  return (
    <main className="auth-layout">
      <section className="panel auth-panel" aria-labelledby="auth-heading">
        <div className="brand"><div className="brand-icon"><Activity aria-hidden="true" size={23} /></div>DeployMate</div>
        <h1 id="auth-heading">{register ? "Accept your invitation" : "Sign in to DeployMate"}</h1>
        <p>{register ? "Use the email address your invitation was issued for." : "Access your private deployment dashboard."}</p>
        <form key={String(register)} onSubmit={submit} aria-busy={busy} aria-describedby={message ? "auth-message" : undefined}>
          <fieldset disabled={busy}>
            {register && <label>Name<input name="name" autoComplete="name" required maxLength={100} /></label>}
            <label>Email address<input type="email" name="email" autoComplete="username" required maxLength={320} /></label>
            <div className="auth-password">
              <label htmlFor="auth-password">Password</label>
              <div className="auth-password-input">
                <input id="auth-password" type={visible ? "text" : "password"} name="password"
                  autoComplete={register ? "new-password" : "current-password"} required maxLength={128}
                  minLength={register ? 15 : undefined} aria-describedby={register ? "password-hint" : undefined} />
                <button type="button" className="refresh-button" aria-controls="auth-password"
                  aria-label={visible ? "Hide password" : "Show password"} onClick={() => setVisible(!visible)}>
                  {visible ? <EyeOff aria-hidden="true" size={18} /> : <Eye aria-hidden="true" size={18} />}
                </button>
              </div>
              {register && <small id="password-hint">Use at least 15 characters. A passphrase works well.</small>}
            </div>
            {register && <label>Invitation code<input type="password" name="invitation_code" required
              autoComplete="off" spellCheck={false} maxLength={64} /></label>}
            {message && <p id="auth-message" role="status">{message}</p>}
            <button className="primary-button auth-submit" type="submit">
              {busy ? "Please wait…" : register ? "Create account" : "Sign in"}
            </button>
          </fieldset>
        </form>
        <button type="button" className="refresh-button" disabled={busy} onClick={() => {
          setRegister(!register);
          setVisible(false);
          setModeError(null);
        }}>{register ? "Back to sign in" : "I have an invitation"}</button>
      </section>
    </main>
  );
}
