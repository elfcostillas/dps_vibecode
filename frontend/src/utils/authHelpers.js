export function normalizeServerErrors(rawErrors) {
  const normalized = {};
  if (!rawErrors || typeof rawErrors !== 'object') {
    return normalized;
  }
  for (const [field, messages] of Object.entries(rawErrors)) {
    if (Array.isArray(messages) && messages.length > 0) {
      normalized[field] = String(messages[0]);
    }
  }
  return normalized;
}

export function getPasswordStrength(password) {
  if (!password) {
    return { score: 0, label: '', barClass: 'bg-slate-200 w-0' };
  }
  let score = 0;
  if (password.length >= 8) score += 1;
  if (/[A-Z]/.test(password) && /[a-z]/.test(password)) score += 1;
  if (/\d/.test(password)) score += 1;
  if (/[^A-Za-z0-9]/.test(password) || password.length >= 12) score += 1;

  const labels = ['', 'Weak', 'Fair', 'Good', 'Strong'];
  const classes = [
    'bg-slate-200 w-0',
    'bg-red-500 w-1/4',
    'bg-amber-500 w-2/4',
    'bg-blue-500 w-3/4',
    'bg-emerald-500 w-full',
  ];

  return {
    score,
    label: labels[score] || '',
    barClass: classes[score] || classes[0],
  };
}
