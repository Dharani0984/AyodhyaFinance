// @vitest-environment jsdom
import React from 'react';
import {afterEach, describe, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import LoginScreen from './LoginScreen.jsx';

afterEach(cleanup);

describe('LoginScreen',()=>{
  it('preserves the existing form names, required fields and autocomplete semantics',()=>{
    render(<LoginScreen onSignIn={vi.fn()}/>);
    const identifier=screen.getByLabelText('Mobile number, email or employee code');
    const password=screen.getByLabelText('Password');
    expect(identifier.name).toBe('identifier');
    expect(identifier.required).toBe(true);
    expect(identifier.autocomplete).toBe('username');
    expect(password.name).toBe('password');
    expect(password.required).toBe(true);
    expect(password.autocomplete).toBe('current-password');
    expect(password.type).toBe('password');
  });

  it('reveals and hides the same password without submitting the form',()=>{
    const onSignIn=vi.fn();
    render(<LoginScreen onSignIn={onSignIn}/>);
    const password=screen.getByLabelText('Password');
    fireEvent.change(password,{target:{value:'synthetic-password'}});
    fireEvent.click(screen.getByRole('button',{name:'Show password'}));
    expect(password.type).toBe('text');
    expect(password.value).toBe('synthetic-password');
    fireEvent.click(screen.getByRole('button',{name:'Hide password'}));
    expect(password.type).toBe('password');
    expect(password.value).toBe('synthetic-password');
    expect(onSignIn).not.toHaveBeenCalled();
  });

  it('reports Caps Lock on keyboard events and clears it on blur',()=>{
    render(<LoginScreen onSignIn={vi.fn()}/>);
    const password=screen.getByLabelText('Password');
    function capsEvent(type,on){
      const event=new KeyboardEvent(type,{bubbles:true,key:'A'});
      Object.defineProperty(event,'getModifierState',{value:modifier=>modifier==='CapsLock'&&on});
      fireEvent(password,event);
    }
    capsEvent('keydown',true);
    expect(screen.getByText('Caps Lock is on.')).toBeTruthy();
    expect(password.getAttribute('aria-describedby')).toBe('af-auth-caps');
    capsEvent('keyup',false);
    expect(screen.queryByText('Caps Lock is on.')).toBeNull();
    capsEvent('keydown',true);
    fireEvent.blur(password);
    expect(screen.queryByText('Caps Lock is on.')).toBeNull();
  });

  it('does not expose credentials or form controls during session restoration',()=>{
    render(<LoginScreen restoringSession onSignIn={vi.fn()}/>);
    expect(screen.getByRole('status').textContent).toContain('Checking your session');
    expect(screen.queryByLabelText('Password')).toBeNull();
    expect(screen.queryByRole('button',{name:'Sign in'})).toBeNull();
  });

  it('masks the password on submission and protects against repeated submits while in flight',async()=>{
    let resolve;
    const pending=new Promise(done=>{resolve=done;});
    let payload;
    const onSignIn=vi.fn(event=>{payload=Object.fromEntries(new FormData(event.currentTarget));return pending;});
    const {rerender}=render(<LoginScreen onSignIn={onSignIn}/>);
    const identifier=screen.getByLabelText('Mobile number, email or employee code');
    const password=screen.getByLabelText('Password');
    fireEvent.change(identifier,{target:{value:'TEST01'}});
    fireEvent.change(password,{target:{value:'synthetic-password'}});
    fireEvent.click(screen.getByRole('button',{name:'Show password'}));
    const form=screen.getByRole('button',{name:'Sign in'}).closest('form');
    fireEvent.submit(form);
    fireEvent.submit(form);
    expect(onSignIn).toHaveBeenCalledTimes(1);
    expect(payload).toEqual({identifier:'TEST01',password:'synthetic-password'});
    expect(password.type).toBe('password');
    rerender(<LoginScreen onSignIn={onSignIn} busy/>);
    expect(screen.getByRole('button',{name:'Signing in…'}).disabled).toBe(true);
    expect(password.readOnly).toBe(true);
    expect(screen.getByRole('button',{name:'Show password'}).disabled).toBe(true);
    fireEvent.submit(form);
    expect(onSignIn).toHaveBeenCalledTimes(1);
    resolve();
    rerender(<LoginScreen onSignIn={onSignIn} notice="Sign in failed."/>);
    expect(screen.getByRole('alert').textContent).toContain('Sign in failed.');
    await waitFor(()=>expect(screen.getByRole('button',{name:'Sign in'}).disabled).toBe(false));
  });

  it('renders safe failure copy without exposing a raw exception',()=>{
    const {rerender}=render(<LoginScreen notice="Your session expired. Please sign in again." onSignIn={vi.fn()}/>);
    expect(screen.getByRole('alert').textContent).toContain('Your session expired');
    rerender(<LoginScreen notice="Traceback: password=secret" onSignIn={vi.fn()}/>);
    expect(screen.getByRole('alert').textContent).toBe('Unable to sign in. Please retry.');
  });
});
