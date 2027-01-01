// @vitest-environment jsdom
import React from 'react';
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import QueryFormDialog from './QueryFormDialog.jsx';

afterEach(cleanup);

it('keeps failed query input, prevents duplicate submits and closes on successful retry',async()=>{
  let resolve;
  const next=new Promise(r=>{resolve=r;});
  const submit=vi.fn().mockImplementationOnce(async()=>next).mockResolvedValueOnce(true);
  render(<QueryFormDialog onSubmit={submit}><label>Subject<input required name="subject"/></label></QueryFormDialog>);
  const trigger=screen.getByRole('button',{name:'Raise query'});
  fireEvent.click(trigger);
  const dialog=screen.getByRole('dialog',{name:'Raise query'});
  const subject=within(dialog).getByLabelText('Subject');
  fireEvent.change(subject,{target:{value:'Synthetic query'}});
  fireEvent.submit(subject.form);
  fireEvent.submit(subject.form);
  expect(submit).toHaveBeenCalledTimes(1);
  expect(within(dialog).getByRole('button',{name:'Cancel'}).disabled).toBe(true);
  resolve(false);
  await within(dialog).findByRole('alert');
  expect(subject.value).toBe('Synthetic query');
  fireEvent.submit(subject.form);
  await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  expect(submit).toHaveBeenCalledTimes(2);
  expect(document.activeElement).toBe(trigger);
});
