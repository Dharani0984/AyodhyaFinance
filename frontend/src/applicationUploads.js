function responseMessage(data, fallback) {
  const detail = data?.detail;
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail === 'object') {
    const message = detail.message || detail.error;
    const fields = detail.errors || detail.missing_fields || [];
    const mapped = Array.isArray(fields) ? fields.map(item => typeof item === 'string' ? item : item?.message).filter(Boolean) : [];
    if (message || mapped.length) return [message, ...mapped].filter(Boolean).join(' · ');
  }
  return fallback;
}

/** Upload using a captured form reference; clear it only after a successful server response. */
export async function uploadAndResetForm(form, url, {fetcher = fetch, fallback = 'Upload failed.', body = null} = {}) {
  if (!form) throw new Error('The upload form is no longer available. Please try again.');
  body = body || new FormData(form);
  let response;
  try {
    response = await fetcher(url, {method:'POST',credentials:'include',body});
  } catch {
    throw new Error('Could not reach the upload service. Check your connection and retry.');
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || data?.success === false || data?.status === false || data?.detail || data?.errors?.length) {
    const error = new Error(responseMessage(data, fallback));
    error.responseData = data;
    throw error;
  }
  if (!data || (!data.id && !(Array.isArray(data.items) && data.items.length && data.items.every(item=>item.id)))) throw new Error('The server returned an invalid upload result. Please retry.');
  if (form.isConnected) form.reset();
  return data;
}
