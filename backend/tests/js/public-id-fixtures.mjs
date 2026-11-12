// Synthetic canonical UUIDv4-shaped fixture IDs. Never used by application code.
export const u = (n) => typeof n === 'number' ? `00000000-0000-4000-8000-${String(n).padStart(12, '0')}` : n;
