import React, { useEffect, useState } from 'react';
import { ArrowLeft, ArrowRight, Brain, CheckCircle2, Eye, EyeOff, KeyRound, Mail, AlertTriangle } from 'lucide-react';
import { authApi } from '../../services/apiClient.js';

function AuthLayout({ title, subtitle, onNavigate, children }) {
  return (
    <div className="min-h-screen bg-[#F8FAF9] text-[#1A2822] flex flex-col justify-between p-4 sm:p-8">
      <div className="max-w-md w-full mx-auto flex items-center justify-between">
        <button
          type="button"
          onClick={() => onNavigate('/')}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#123D32] hover:text-[#176B50] cursor-pointer"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Back to Home</span>
        </button>
        <div className="flex items-center gap-2 text-[#123D32]">
          <Brain className="w-4 h-4 text-[#176B50]" />
          <span className="font-brand font-bold text-xs tracking-wider">RESEARCH SCHOLAR AI</span>
        </div>
      </div>

      <main className="max-w-md w-full mx-auto my-8 bg-white border border-[#D1DFD6] rounded-xl p-6 sm:p-8 shadow-xs space-y-6">
        <div className="space-y-1.5 border-b border-[#E8F1EA] pb-4">
          <h1 className="font-serif text-2xl font-bold text-[#123D32]">{title}</h1>
          <p className="text-xs text-[#4A5D54] leading-relaxed">{subtitle}</p>
        </div>
        {children}
      </main>

      <footer className="max-w-md w-full mx-auto text-center text-[11px] text-[#557063]">
        ResearchScholar AI · Secure Academic Research Workspace
      </footer>
    </div>
  );
}

export function LoginPage({ onAuthSuccess, onNavigate }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      const data = await authApi.login({ email: email.trim(), password });
      onAuthSuccess(data.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AuthLayout
      title="Sign in to your workspace"
      subtitle="Access your research projects, discovered paper corpora, validation audits, and academic reports."
      onNavigate={onNavigate}
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {error && (
          <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-lg p-3 text-xs flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        <div>
          <label htmlFor="login-email" className="block text-xs font-semibold text-[#123D32] mb-1">
            Email Address
          </label>
          <input
            id="login-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="researcher@university.edu"
            className="w-full px-3.5 py-2.5 rounded-lg border border-[#D1DFD6] text-sm text-[#1A2822] focus:outline-none focus:ring-2 focus:ring-[#176B50]"
          />
        </div>

        <div>
          <div className="flex items-center justify-between mb-1">
            <label htmlFor="login-password" className="block text-xs font-semibold text-[#123D32]">
              Password
            </label>
            <button
              type="button"
              onClick={() => onNavigate('/forgot-password')}
              className="text-xs font-medium text-[#176B50] hover:underline cursor-pointer"
            >
              Forgot Password?
            </button>
          </div>
          <div className="relative">
            <input
              id="login-password"
              type={showPassword ? 'text' : 'password'}
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              className="w-full px-3.5 py-2.5 pr-10 rounded-lg border border-[#D1DFD6] text-sm text-[#1A2822] focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
            <button
              type="button"
              onClick={() => setShowPassword((prev) => !prev)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-[#557063] hover:text-[#123D32] cursor-pointer"
            >
              {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>
        </div>

        <button
          type="submit"
          disabled={isSubmitting}
          className="w-full bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-sm font-semibold py-2.5 rounded-lg transition-colors flex items-center justify-center gap-2 cursor-pointer"
        >
          <span>{isSubmitting ? 'Signing in...' : 'Login'}</span>
          <ArrowRight className="w-4 h-4" />
        </button>
      </form>

      <div className="pt-3 border-t border-[#E8F1EA] text-center text-xs text-[#4A5D54]">
        Need a researcher account?{' '}
        <button
          type="button"
          onClick={() => onNavigate('/register')}
          className="font-semibold text-[#123D32] hover:underline cursor-pointer"
        >
          Create an account
        </button>
      </div>
    </AuthLayout>
  );
}

export function RegisterPage({ onAuthSuccess, onNavigate }) {
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [institution, setInstitution] = useState('');
  const [researchField, setResearchField] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [termsAccepted, setTermsAccepted] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    if (password !== confirmPassword) {
      setError('Password and confirmation do not match.');
      return;
    }
    if (!termsAccepted) {
      setError('Please accept the Academic Research Integrity & Terms of Service.');
      return;
    }
    setIsSubmitting(true);
    try {
      const data = await authApi.register({
        full_name: fullName.trim(),
        email: email.trim(),
        institution: institution.trim() || null,
        research_field: researchField.trim() || null,
        password,
        confirm_password: confirmPassword,
        terms_accepted: termsAccepted
      });
      onAuthSuccess(data.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AuthLayout
      title="Create your researcher account"
      subtitle="Start running isolated, persisted literature discovery, PDF extraction, and evidence-graded gap analyses."
      onNavigate={onNavigate}
    >
      <form onSubmit={handleSubmit} className="space-y-3.5">
        {error && (
          <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-lg p-3 text-xs flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        <div>
          <label htmlFor="reg-name" className="block text-xs font-semibold text-[#123D32] mb-1">
            Full Name *
          </label>
          <input
            id="reg-name"
            type="text"
            required
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Dr. Ada Lovelace"
            className="w-full px-3.5 py-2 rounded-lg border border-[#D1DFD6] text-sm text-[#1A2822] focus:outline-none focus:ring-2 focus:ring-[#176B50]"
          />
        </div>

        <div>
          <label htmlFor="reg-email" className="block text-xs font-semibold text-[#123D32] mb-1">
            Academic / Work Email *
          </label>
          <input
            id="reg-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="ada@university.edu"
            className="w-full px-3.5 py-2 rounded-lg border border-[#D1DFD6] text-sm text-[#1A2822] focus:outline-none focus:ring-2 focus:ring-[#176B50]"
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label htmlFor="reg-inst" className="block text-xs font-semibold text-[#123D32] mb-1">
              Institution (Optional)
            </label>
            <input
              id="reg-inst"
              type="text"
              value={institution}
              onChange={(e) => setInstitution(e.target.value)}
              placeholder="University / Lab"
              className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs text-[#1A2822] focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
          </div>
          <div>
            <label htmlFor="reg-field" className="block text-xs font-semibold text-[#123D32] mb-1">
              Research Field (Optional)
            </label>
            <input
              id="reg-field"
              type="text"
              value={researchField}
              onChange={(e) => setResearchField(e.target.value)}
              placeholder="e.g. Bioinformatics"
              className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs text-[#1A2822] focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
          </div>
        </div>

        <div>
          <label htmlFor="reg-password" className="block text-xs font-semibold text-[#123D32] mb-1">
            Password *
          </label>
          <div className="relative">
            <input
              id="reg-password"
              type={showPassword ? 'text' : 'password'}
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Min 8 chars, upper, lower & digit"
              className="w-full px-3.5 py-2 pr-10 rounded-lg border border-[#D1DFD6] text-sm text-[#1A2822] focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
            <button
              type="button"
              onClick={() => setShowPassword((prev) => !prev)}
              aria-label={showPassword ? 'Hide password' : 'Show password'}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-[#557063] hover:text-[#123D32] cursor-pointer"
            >
              {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>
        </div>

        <div>
          <label htmlFor="reg-confirm" className="block text-xs font-semibold text-[#123D32] mb-1">
            Confirm Password *
          </label>
          <input
            id="reg-confirm"
            type={showPassword ? 'text' : 'password'}
            required
            minLength={8}
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            placeholder="Re-enter password"
            className="w-full px-3.5 py-2 rounded-lg border border-[#D1DFD6] text-sm text-[#1A2822] focus:outline-none focus:ring-2 focus:ring-[#176B50]"
          />
        </div>

        <label className="flex items-start gap-2 text-xs text-[#395147] cursor-pointer pt-1">
          <input
            type="checkbox"
            checked={termsAccepted}
            onChange={(e) => setTermsAccepted(e.target.checked)}
            className="mt-0.5 accent-[#123D32]"
          />
          <span>
            I accept the Terms of Service and confirm that uploaded manuscripts are authorized for research analysis.
          </span>
        </label>

        <button
          type="submit"
          disabled={isSubmitting}
          className="w-full bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-sm font-semibold py-2.5 rounded-lg transition-colors flex items-center justify-center gap-2 cursor-pointer"
        >
          <span>{isSubmitting ? 'Creating Account...' : 'Create Account'}</span>
          <ArrowRight className="w-4 h-4" />
        </button>
      </form>

      <div className="pt-3 border-t border-[#E8F1EA] text-center text-xs text-[#4A5D54]">
        Already registered?{' '}
        <button
          type="button"
          onClick={() => onNavigate('/login')}
          className="font-semibold text-[#123D32] hover:underline cursor-pointer"
        >
          Sign in instead
        </button>
      </div>
    </AuthLayout>
  );
}

export function ForgotPasswordPage({ onNavigate, onTokenGenerated }) {
  const [email, setEmail] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      const data = await authApi.forgotPassword(email.trim());
      setResult(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AuthLayout
      title="Reset your password"
      subtitle="Enter your account email to generate a secure password reset token valid for 30 minutes."
      onNavigate={onNavigate}
    >
      {result ? (
        <div className="space-y-4 text-xs">
          <div className="bg-emerald-50 border border-emerald-200 text-emerald-950 rounded-lg p-4 space-y-2">
            <div className="font-semibold flex items-center gap-1.5">
              <CheckCircle2 className="w-4 h-4 text-[#176B50]" />
              <span>Reset Request Processed</span>
            </div>
            <p className="leading-relaxed">{result.message}</p>
            {result.reset_token_preview && (
              <div className="mt-2 bg-white border border-emerald-200 rounded p-2.5 space-y-1">
                <div className="text-[11px] font-semibold text-[#123D32]">Development Token Preview:</div>
                <code className="block font-mono text-[11px] break-all text-[#176B50]">
                  {result.reset_token_preview}
                </code>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => {
              if (result.reset_token_preview && onTokenGenerated) {
                onTokenGenerated(result.reset_token_preview);
              }
              const target = result.reset_token_preview
                ? `/reset-password?token=${encodeURIComponent(result.reset_token_preview)}`
                : '/reset-password';
              onNavigate(target);
            }}
            className="w-full bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold py-2.5 rounded-lg cursor-pointer flex items-center justify-center gap-1.5"
          >
            <KeyRound className="w-3.5 h-3.5" />
            <span>Proceed to Reset Password</span>
          </button>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          {error && (
            <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-lg p-3 text-xs">
              {error}
            </div>
          )}
          <div>
            <label htmlFor="forgot-email" className="block text-xs font-semibold text-[#123D32] mb-1">
              Account Email Address
            </label>
            <input
              id="forgot-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="researcher@university.edu"
              className="w-full px-3.5 py-2.5 rounded-lg border border-[#D1DFD6] text-sm focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
          </div>
          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-sm font-semibold py-2.5 rounded-lg cursor-pointer flex items-center justify-center gap-1.5"
          >
            <Mail className="w-4 h-4" />
            <span>{isSubmitting ? 'Generating Token...' : 'Request Reset Token'}</span>
          </button>
        </form>
      )}
      <div className="pt-3 border-t border-[#E8F1EA] text-center text-xs">
        <button
          type="button"
          onClick={() => onNavigate('/login')}
          className="font-semibold text-[#123D32] hover:underline cursor-pointer"
        >
          Return to Login
        </button>
      </div>
    </AuthLayout>
  );
}

export function ResetPasswordPage({ initialToken = '', onNavigate }) {
  const [token, setToken] = useState(initialToken);
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (initialToken) setToken(initialToken);
  }, [initialToken]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    if (newPassword !== confirmPassword) {
      setError('New passwords do not match.');
      return;
    }
    setIsSubmitting(true);
    try {
      await authApi.resetPassword({
        token: token.trim(),
        new_password: newPassword,
        confirm_password: confirmPassword
      });
      setDone(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AuthLayout
      title="Set a new password"
      subtitle="Enter your single-use reset token and choose a strong password."
      onNavigate={onNavigate}
    >
      {done ? (
        <div className="space-y-4 text-xs">
          <div className="bg-emerald-50 border border-emerald-200 text-emerald-950 rounded-lg p-4 space-y-1.5">
            <div className="font-semibold flex items-center gap-1.5">
              <CheckCircle2 className="w-4 h-4 text-[#176B50]" />
              <span>Password Updated</span>
            </div>
            <p>Your password has been changed and previous refresh sessions were invalidated.</p>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('/login')}
            className="w-full bg-[#123D32] hover:bg-[#176B50] text-white text-xs font-semibold py-2.5 rounded-lg cursor-pointer"
          >
            Sign In with New Password
          </button>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-3.5">
          {error && (
            <div role="alert" className="bg-red-50 border border-red-200 text-red-900 rounded-lg p-3 text-xs">
              {error}
            </div>
          )}
          <div>
            <label htmlFor="reset-token" className="block text-xs font-semibold text-[#123D32] mb-1">
              Reset Token
            </label>
            <input
              id="reset-token"
              type="text"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Paste reset token"
              className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs font-mono focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
          </div>
          <div>
            <label htmlFor="reset-pw" className="block text-xs font-semibold text-[#123D32] mb-1">
              New Password
            </label>
            <input
              id="reset-pw"
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Min 8 chars, upper, lower & digit"
              className="w-full px-3.5 py-2 rounded-lg border border-[#D1DFD6] text-sm focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
          </div>
          <div>
            <label htmlFor="reset-pw2" className="block text-xs font-semibold text-[#123D32] mb-1">
              Confirm New Password
            </label>
            <input
              id="reset-pw2"
              type="password"
              required
              minLength={8}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className="w-full px-3.5 py-2 rounded-lg border border-[#D1DFD6] text-sm focus:outline-none focus:ring-2 focus:ring-[#176B50]"
            />
          </div>
          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-sm font-semibold py-2.5 rounded-lg cursor-pointer"
          >
            {isSubmitting ? 'Resetting Password...' : 'Update Password'}
          </button>
        </form>
      )}
    </AuthLayout>
  );
}
