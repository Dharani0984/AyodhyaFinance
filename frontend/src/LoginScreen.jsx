import React, {useRef, useState} from 'react';
import logo from './assets/ayodhya-finance.webp';
import {safeMessage} from './apiError';
import './login.css';

export default function LoginScreen({restoringSession=false, busy=false, notice='', onSignIn}) {
  const [revealed,setRevealed]=useState(false);
  const [capsLock,setCapsLock]=useState(false);
  const inFlight=useRef(false);

  function checkCapsLock(event){
    setCapsLock(Boolean(event.getModifierState?.('CapsLock')));
  }

  async function submit(event){
    event.preventDefault();
    if(busy||restoringSession||inFlight.current)return;
    inFlight.current=true;
    setRevealed(false);
    setCapsLock(false);
    try { await onSignIn(event); }
    finally { inFlight.current=false; }
  }

  return <main className="af-auth">
    <div className="af-auth-shell">
      <section className="af-auth-brand" aria-label="Ayodhya Finance">
        <img className="af-auth-logo" src={logo} alt="Ayodhya Finance" width="594" height="335"/>
        <div className="af-auth-brand-copy">
          <h1>Loan origination<br className="af-auth-title-break"/> workspace<span>.</span></h1>
          <p>Application, credit and disbursement operations, connected in one place.</p>
        </div>
        <div className="af-auth-brand-footer">Authorized employee access</div>
        <div className="af-auth-orbit" aria-hidden="true"><i/><i/><i/></div>
      </section>
      <section className="af-auth-content" aria-labelledby="af-auth-heading">
        {restoringSession?<div className="af-auth-restore" role="status">
          <div className="af-auth-loader" aria-hidden="true"/>
          <h2 id="af-auth-heading">Checking your session…</h2>
          <p>Verifying your workspace access.</p>
        </div>:<form className="af-auth-form" onSubmit={submit} aria-busy={busy}>
          <header className="af-auth-form-header">
            <h2 id="af-auth-heading">Employee sign in</h2>
            <p>Use your employee credentials to continue.</p>
          </header>
          {notice&&<div className="af-auth-alert" role="alert">{safeMessage(notice,'Unable to sign in. Please retry.')}</div>}
          <div className="af-auth-fields">
            <label htmlFor="af-auth-identifier">Mobile number, email or employee code</label>
            <input id="af-auth-identifier" name="identifier" required autoComplete="username" autoCapitalize="none" spellCheck={false} readOnly={busy} placeholder="Enter your sign-in ID"/>
            <label htmlFor="af-auth-password">Password</label>
            <div className="af-auth-password">
              <input id="af-auth-password" name="password" type={revealed&&!busy?'text':'password'} required autoComplete="current-password" autoCapitalize="none" spellCheck={false} readOnly={busy}
                aria-describedby="af-auth-caps" placeholder="Enter your password" onKeyDown={checkCapsLock} onKeyUp={checkCapsLock} onBlur={()=>setCapsLock(false)}/>
              <button className="af-auth-password-toggle" type="button" disabled={busy} aria-label={revealed?'Hide password':'Show password'} aria-controls="af-auth-password" onClick={()=>setRevealed(value=>!value)}>{revealed?'Hide':'Show'}</button>
            </div>
            <div id="af-auth-caps" className="af-auth-caps" aria-live="polite">{capsLock&&<span>Caps Lock is on.</span>}</div>
          </div>
          <button type="submit" className="af-auth-submit" disabled={busy}>
            {busy&&<span className="af-auth-inline-loader" aria-hidden="true"/>}
            {busy?'Signing in…':'Sign in'}
          </button>
          <p className="af-auth-help">Need help accessing your account? Contact your administrator.</p>
        </form>}
      </section>
    </div>
  </main>;
}
