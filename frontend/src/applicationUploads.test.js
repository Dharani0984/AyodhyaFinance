// @vitest-environment jsdom
import {afterEach, describe, expect, it, vi} from 'vitest';
import {cleanup} from '@testing-library/react';
import {uploadAndResetForm} from './applicationUploads';

afterEach(cleanup);

describe('application upload forms', () => {
  it('uploads, clears the captured form after success, and can upload again', async () => {
    const form = document.createElement('form');
    const input = document.createElement('input');
    input.name = 'document_code'; input.value = 'aadhaar';
    form.append(input); document.body.append(form);
    const fetcher = vi.fn().mockResolvedValue({ok: true, json: async () => ({id: 12, status: 'queued'})});

    const result = await uploadAndResetForm(form, '/documents', {fetcher});
    expect(result.id).toBe(12);
    expect(input.value).toBe('');
    input.value = 'pan';
    await uploadAndResetForm(form, '/documents', {fetcher});
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it('preserves multipart files and types captured before busy disables the controls', async () => {
    const form = document.createElement('form');
    const type = document.createElement('input');
    type.name = 'photo_types'; type.value = 'house'; form.append(type);
    const body = new FormData(form);
    body.append('files', new File(['image'], 'house.png', {type:'image/png'}));
    type.disabled = true;
    const fetcher = vi.fn().mockResolvedValue({ok:true,json:async()=>({items:[{id:1}]})});
    await uploadAndResetForm(form, '/psr/photos', {body,fetcher});
    const sent = fetcher.mock.calls[0][1].body;
    expect(sent.get('photo_types')).toBe('house');
    expect(sent.get('files').name).toBe('house.png');
  });

  it('keeps the form values and returns a friendly server error on failure', async () => {
    const form = document.createElement('form');
    const input = document.createElement('input');
    input.name = 'file'; input.value = 'keep'; form.append(input); document.body.append(form);
    const fetcher = vi.fn().mockResolvedValue({ok: false, json: async () => ({detail: {message: 'Unsupported file', errors: [{message: 'Use PDF'}]}})});
    await expect(uploadAndResetForm(form, '/documents', {fetcher})).rejects.toThrow('Unsupported file · Use PDF');
    expect(input.value).toBe('keep');
  });
});
