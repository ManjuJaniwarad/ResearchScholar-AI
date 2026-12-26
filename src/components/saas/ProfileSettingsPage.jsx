import React, { useEffect, useState } from 'react';
import { Cpu, Database, KeyRound, Save, UserCheck } from 'lucide-react';
import { agentsApi, ragApi, usersApi } from '../../services/apiClient.js';

export default function ProfileSettingsPage({
  user,
  onUserUpdated,
  llmStatus,
  mode = 'all', // 'all' | 'profile' | 'settings'
  showToast = () => {}
}) {
  const [fullName, setFullName] = useState(user?.full_name || '');
  const [institution, setInstitution] = useState(user?.institution || '');
  const [orcid, setOrcid] = useState(user?.orcid || '');
  const [researchField, setResearchField] = useState(user?.research_field || '');
  const [ieeeInstitutionalUrl, setIeeeInstitutionalUrl] = useState(user?.ieee_institutional_url || '');
  const [savingProfile, setSavingProfile] = useState(false);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [changingPw, setChangingPw] = useState(false);

  const [ragInfo, setRagInfo] = useState(null);
  const [agentsInfo, setAgentsInfo] = useState([]);

  useEffect(() => {
    setFullName(user?.full_name || '');
    setInstitution(user?.institution || '');
    setOrcid(user?.orcid || '');
    setResearchField(user?.research_field || '');
    setIeeeInstitutionalUrl(user?.ieee_institutional_url || '');
  }, [user]);

  useEffect(() => {
    let active = true;
    Promise.all([
      ragApi.health().catch(() => null),
      agentsApi.status().catch(() => null)
    ]).then(([r, a]) => {
      if (!active) return;
      if (r) setRagInfo(r);
      if (a?.agents) setAgentsInfo(a.agents);
    });
    return () => {
      active = false;
    };
  }, []);

  const handleSaveProfile = async (e) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      const updated = await usersApi.updateMe({
        full_name: fullName.trim(),
        institution: institution.trim(),
        orcid: orcid.trim(),
        research_field: researchField.trim(),
        ieee_institutional_url: ieeeInstitutionalUrl.trim()
      });
      if (onUserUpdated) onUserUpdated(updated);
      showToast('Profile and institutional settings updated.', 'success');
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setSavingProfile(false);
    }
  };

  const handleChangePassword = async (e) => {
    e.preventDefault();
    if (newPassword !== confirmPassword) {
      showToast('New passwords do not match.', 'error');
      return;
    }
    setChangingPw(true);
    try {
      await usersApi.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
        confirm_password: confirmPassword
      });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      showToast('Password updated cleanly.', 'success');
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setChangingPw(false);
    }
  };

  const showProfileSection = mode === 'all' || mode === 'profile';
  const showSettingsSection = mode === 'all' || mode === 'settings';

  const heading =
    mode === 'profile'
      ? 'Researcher Profile'
      : mode === 'settings'
        ? 'Local AI, RAG & Security Settings'
        : 'Profile and Settings';

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      <div className="border-b border-[#D7E8DC] pb-4">
        <h1 className="font-serif text-2xl font-bold text-[#123D32]">{heading}</h1>
        <p className="text-xs text-[#4A5D54] mt-1">
          Manage your academic identity, institutional IEEE access template, password security, and local Ollama + FAISS runtime configuration.
        </p>
      </div>

      {/* Local Ollama & FAISS RAG Status */}
      {showSettingsSection && (
        <section className="bg-white border border-[#D1DFD6] rounded-xl p-5 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2">
              <Cpu className="w-4 h-4 text-[#176B50]" />
              <span>Local Ollama LLM &amp; FAISS Vector RAG Status</span>
            </h2>
            <span className="font-mono font-semibold text-[#123D32]">
              {llmStatus?.status === 'ready'
                ? 'Ollama & Embeddings Ready'
                : llmStatus?.ollama_reachable
                  ? 'Model Pull Required'
                  : 'Ollama Daemon Offline'}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
            <div className="bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-3">
              <div className="text-[10px] uppercase font-mono text-[#557063]">Reasoning Model</div>
              <div className="font-mono font-semibold text-[#123D32] mt-0.5">
                {llmStatus?.model || 'qwen2.5:7b-instruct'}
              </div>
            </div>
            <div className="bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-3">
              <div className="text-[10px] uppercase font-mono text-[#557063]">Embedding Model</div>
              <div className="font-mono font-semibold text-[#123D32] mt-0.5">
                {llmStatus?.embedding_model || ragInfo?.embedding_model || 'nomic-embed-text'}
              </div>
            </div>
            <div className="bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-3">
              <div className="text-[10px] uppercase font-mono text-[#557063]">Vector Store</div>
              <div className="font-mono font-semibold text-[#123D32] mt-0.5 flex items-center gap-1.5">
                <Database className="w-3.5 h-3.5 text-[#176B50]" />
                <span>{(ragInfo?.vector_store || llmStatus?.vector_store || 'faiss').toUpperCase()}</span>
              </div>
            </div>
          </div>

          {llmStatus?.status !== 'ready' && (
            <div className="bg-[#FEF9E7] border border-[#E5C97B] rounded-lg p-3 space-y-1 text-[#6B4E00]">
              <div className="font-semibold">Local CLI Setup Commands</div>
              <pre className="font-mono text-[11px] whitespace-pre-wrap">
                {`ollama serve\nollama pull ${llmStatus?.model || 'qwen2.5:7b-instruct'}\nollama pull ${llmStatus?.embedding_model || 'nomic-embed-text'}`}
              </pre>
            </div>
          )}

          {agentsInfo.length > 0 && (
            <div className="pt-2 border-t border-[#E8F1EA] space-y-1.5">
              <div className="text-[11px] font-mono uppercase text-[#557063] font-semibold">
                Registered Specialist Agents ({agentsInfo.length})
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {agentsInfo.map((ag) => (
                  <div key={ag.id} className="bg-[#F8FAF9] border border-[#E8F1EA] rounded-lg p-2.5">
                    <div className="font-semibold text-[#123D32]">{ag.name}</div>
                    <div className="font-mono text-[10px] text-[#557063] mt-0.5">{ag.engine}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* Researcher Profile & IEEE Institutional Template Form */}
      {(showProfileSection || showSettingsSection) && (
        <form onSubmit={handleSaveProfile} className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-4">
          <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2 border-b border-[#E8F1EA] pb-2">
            <UserCheck className="w-4 h-4 text-[#176B50]" />
            <span>{mode === 'settings' ? 'Institutional Access & Profile Preferences' : 'Academic Profile'}</span>
          </h2>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="prof-name" className="block text-xs font-semibold text-[#123D32] mb-1">Full Name</label>
              <input
                id="prof-name"
                type="text"
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-sm"
              />
            </div>
            <div>
              <label htmlFor="prof-email" className="block text-xs font-semibold text-[#123D32] mb-1">Email (Account ID)</label>
              <input
                id="prof-email"
                type="email"
                disabled
                value={user?.email || ''}
                className="w-full px-3 py-2 rounded-lg border border-[#E8F1EA] bg-[#F8FAF9] text-sm text-[#557063]"
              />
            </div>
            <div>
              <label htmlFor="prof-inst" className="block text-xs font-semibold text-[#123D32] mb-1">Institution</label>
              <input
                id="prof-inst"
                type="text"
                value={institution}
                onChange={(e) => setInstitution(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-sm"
              />
            </div>
            <div>
              <label htmlFor="prof-orcid" className="block text-xs font-semibold text-[#123D32] mb-1">ORCID iD</label>
              <input
                id="prof-orcid"
                type="text"
                value={orcid}
                onChange={(e) => setOrcid(e.target.value)}
                placeholder="0000-0000-0000-0000"
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-sm font-mono"
              />
            </div>
          </div>

          <div>
            <label htmlFor="prof-field" className="block text-xs font-semibold text-[#123D32] mb-1">Primary Research Field</label>
            <input
              id="prof-field"
              type="text"
              value={researchField}
              onChange={(e) => setResearchField(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-sm"
            />
          </div>

          <div>
            <label htmlFor="prof-ieee-url" className="block text-xs font-semibold text-[#123D32] mb-1">
              IEEE Institutional Link Template <span className="font-normal text-[#557063]">(optional — never scrapes paywalled full text)</span>
            </label>
            <input
              id="prof-ieee-url"
              type="text"
              value={ieeeInstitutionalUrl}
              onChange={(e) => setIeeeInstitutionalUrl(e.target.value)}
              placeholder="https://ezproxy.university.edu/login?url={url}"
              className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-xs font-mono"
            />
            <p className="text-[11px] text-[#557063] mt-1">
              Supports <code className="font-mono">{'{url}'}</code> or <code className="font-mono">{'{doi}'}</code> placeholders so you can open licensed IEEE PDFs via your library portal and upload them directly to Module 2.
            </p>
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingProfile}
              className="bg-[#123D32] hover:bg-[#176B50] disabled:opacity-60 text-white text-xs font-semibold px-4 py-2 rounded-lg flex items-center gap-1.5 cursor-pointer"
            >
              <Save className="w-3.5 h-3.5" />
              <span>{savingProfile ? 'Saving...' : 'Save Changes'}</span>
            </button>
          </div>
        </form>
      )}

      {/* Change Password Form */}
      {showSettingsSection && (
        <form onSubmit={handleChangePassword} className="bg-white border border-[#D1DFD6] rounded-xl p-6 space-y-4">
          <h2 className="font-serif text-base font-bold text-[#123D32] flex items-center gap-2 border-b border-[#E8F1EA] pb-2">
            <KeyRound className="w-4 h-4 text-[#176B50]" />
            <span>Update Password</span>
          </h2>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label htmlFor="cur-pw" className="block text-xs font-semibold text-[#123D32] mb-1">Current Password</label>
              <input
                id="cur-pw"
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-sm"
              />
            </div>
            <div>
              <label htmlFor="new-pw" className="block text-xs font-semibold text-[#123D32] mb-1">New Password</label>
              <input
                id="new-pw"
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-sm"
              />
            </div>
            <div>
              <label htmlFor="conf-pw" className="block text-xs font-semibold text-[#123D32] mb-1">Confirm Password</label>
              <input
                id="conf-pw"
                type="password"
                required
                minLength={8}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="w-full px-3 py-2 rounded-lg border border-[#D1DFD6] text-sm"
              />
            </div>
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={changingPw}
              className="bg-[#E8F1EA] hover:bg-[#D7E8DC] text-[#123D32] text-xs font-semibold px-4 py-2 rounded-lg cursor-pointer"
            >
              {changingPw ? 'Updating Password...' : 'Change Password'}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
