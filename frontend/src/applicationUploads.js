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
export async function uploadAndResetForm(form, url, {fetcher = fetch, fallback = 'Upload failed.'} = {}) {
  if (!form) throw new Error('The upload form is no longer available. Please try again.');
  const body = new FormData(form);
  const response = await fetcher(url, {method: 'POST', credentials: 'include', body});
  const data = await response.json().catch(() => null);
  if (!response.ok || data?.success === false || data?.status === false || data?.detail?.message) {
    const error = new Error(responseMessage(data, fallback));
    error.responseData = data;
    throw error;
  }
  if (!data || typeof data !== 'object') throw new Error('The server returned an invalid upload result. Please retry.');
  if (form.isConnected) form.reset();
  return data;
}
