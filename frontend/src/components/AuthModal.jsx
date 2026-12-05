import React, { useState } from 'react';
import { X } from 'lucide-react';
import { loginUser, signupUser } from '../api/client.js';

export default function AuthModal({ mode = 'login', onClose, onSuccess, onSwitchMode }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const isSignup = mode === 'signup';

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const res = isSignup
        ? await signupUser(email, password, fullName)
        : await loginUser(email, password);
      if (res?.access_token && res?.user) {
        window.localStorage.setItem('nivmantra_token', res.access_token);
        window.localStorage.setItem('nivmantra_user', JSON.stringify(res.user));
        onSuccess?.(res.user);
      }
    } catch (err) {
      setError(err?.message || 'Authentication failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={isSignup ? 'Create NivMantra Account' : 'Sign In to NivMantra'}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4"
    >
      <div className="glass-panel w-full max-w-md p-6 relative">
        <button
          type="button"
          onClick={onClose}
          aria-label="Close authentication modal"
          className="absolute right-4 top-4 text-slate-400 hover:text-white focus:outline-none focus:ring-2 focus:ring-emerald-400 rounded-lg p-1 cursor-pointer"
        >
          <X className="w-5 h-5" />
        </button>

        <h2 className="text-lg font-extrabold text-white mb-1">
          {isSignup ? 'Create Account' : 'Sign In'}
        </h2>
        <p className="text-xs text-slate-400 mb-4">
          Sync your Watchlist, Portfolio Holdings, and Alerts (NivMantra-compatible JWT auth).
        </p>

        {error && (
          <div role="alert" className="mb-3 rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-xs text-rose-200">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3">
          {isSignup && (
            <div>
              <label htmlFor="auth-fullname" className="block text-xs font-semibold text-slate-300 mb-1">
                Full Name
              </label>
              <input
                id="auth-fullname"
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full rounded-lg border border-white/15 bg-[#09090f] px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-400"
              />
            </div>
          )}

          <div>
            <label htmlFor="auth-email" className="block text-xs font-semibold text-slate-300 mb-1">
              Email
            </label>
            <input
              id="auth-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded-lg border border-white/15 bg-[#09090f] px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-400"
            />
          </div>

          <div>
            <label htmlFor="auth-password" className="block text-xs font-semibold text-slate-300 mb-1">
              Password
            </label>
            <input
              id="auth-password"
              type="password"
              required
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-white/15 bg-[#09090f] px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-400"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-xl bg-gradient-to-r from-amber-400 to-emerald-400 py-2.5 text-sm font-extrabold text-slate-950 hover:brightness-105 disabled:opacity-60 cursor-pointer"
          >
            {submitting ? 'Please wait...' : isSignup ? 'Register' : 'Sign In'}
          </button>
        </form>

        <div className="mt-4 text-center text-xs text-slate-400">
          {isSignup ? 'Already have an account?' : 'Need an account?'}{' '}
          <button
            type="button"
            onClick={() => onSwitchMode?.(isSignup ? 'login' : 'signup')}
            className="text-emerald-400 font-semibold hover:underline cursor-pointer"
          >
            {isSignup ? 'Sign In' : 'Register'}
          </button>
        </div>
      </div>
    </div>
  );
}
