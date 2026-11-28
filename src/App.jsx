import { useEffect, useState } from "react";
import {
  LayoutDashboard,
  Scissors,
  Sparkles,
  Video,
  Upload,
  Play,
  Download,
  Clock,
  Menu,
  X,
  Trash2,
  RefreshCw,
  Film,
  Subtitles,
  WandSparkles,
  CheckCircle2,
  AlertCircle,
  FolderOpen,
  Settings2,
  ExternalLink
} from "lucide-react";
import "./index.css";

const API_BASE = "http://127.0.0.1:5000";

const STYLES = [
  {
    id: "viral-shorts",
    name: "Viral Shorts",
    description: "Bold captions and vibrant colours",
    icon: "🔥"
  },
  {
    id: "podcast",
    name: "Podcast",
    description: "Clean conversational captions",
    icon: "🎙️"
  },
  {
    id: "motivational",
    name: "Motivational",
    description: "Strong contrast and highlighted captions",
    icon: "⚡"
  },
  {
    id: "educational",
    name: "Educational",
    description: "Clear and readable presentation",
    icon: "📚"
  },
  {
    id: "cinematic",
    name: "Cinematic",
    description: "Subtle cinematic colour treatment",
    icon: "🎬"
  },
  {
    id: "storytelling",
    name: "Storytelling",
    description: "Expressive captions and colour",
    icon: "✨"
  }
];

const RATIOS = ["9:16", "16:9", "1:1", "4:5"];
const COUNTS = [1, 3, 5, 10];

const LANGUAGES = [
  { value: "auto", label: "Auto detect" },
  { value: "english", label: "English" },
  { value: "telugu", label: "Telugu" },
  { value: "hindi", label: "Hindi" },
  { value: "tamil", label: "Tamil" }
];

function getClipUrl(url) {
  if (!url) return "";
  if (url.startsWith("http")) return url;
  return `${API_BASE}${url}`;
}

function shortText(text, limit = 170) {
  const clean = (text || "Generated video clip.")
    .replace(/\s+/g, " ")
    .trim();

  return clean.length > limit
    ? clean.slice(0, limit).trimEnd() + "…"
    : clean;
}

function formatDuration(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const minutes = Math.floor(total / 60);
  const remaining = total % 60;
  return `${minutes}:${String(remaining).padStart(2, "0")}`;
}

function App() {
  const [page, setPage] = useState("Dashboard");
  const [mobileOpen, setMobileOpen] = useState(false);

  const [inputMode, setInputMode] = useState("url");
  const [videoUrl, setVideoUrl] = useState("");
  const [video, setVideo] = useState(null);

  const [clipCount, setClipCount] = useState(3);
  const [style, setStyle] = useState("viral-shorts");
  const [aspectRatio, setAspectRatio] = useState("9:16");
  const [outputFormat, setOutputFormat] = useState("mp4");
  const [language, setLanguage] = useState("auto");
  const [subtitles, setSubtitles] = useState(true);
  const [keepAudio, setKeepAudio] = useState(true);

  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState("");
  const [clips, setClips] = useState([]);
  const [myClips, setMyClips] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [deletingId, setDeletingId] = useState(null);

  const [mobileSettingsOpen, setMobileSettingsOpen] = useState(true);

  const navItems = [
    { name: "Dashboard", icon: LayoutDashboard },
    { name: "Generate Clips", icon: Sparkles },
    { name: "My Clips", icon: FolderOpen }
  ];

  function navigate(nextPage) {
    setPage(nextPage);
    setMobileOpen(false);
    setError("");
  }

  async function loadHistory() {
    setLoadingHistory(true);

    try {
      const response = await fetch(`${API_BASE}/api/clips`);
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || "Could not load clip history.");
      }

      setMyClips(
        (data.clips || []).map(clip => ({
          ...clip,
          url: getClipUrl(clip.url)
        }))
      );
    } catch (err) {
      console.error("History loading error:", err);
    } finally {
      setLoadingHistory(false);
    }
  }

  useEffect(() => {
    loadHistory();
  }, []);

  function clearInput() {
    setVideo(null);
    setVideoUrl("");
    setClips([]);
    setError("");
  }

  async function generateClips() {
    if (processing) return;

    if (inputMode === "url" && !videoUrl.trim()) {
      setError("Please paste a video URL first.");
      return;
    }

    if (inputMode === "upload" && !video) {
      setError("Please select a video first.");
      return;
    }

    if (inputMode === "url") {
      try {
        const parsed = new URL(videoUrl.trim());

        if (!["http:", "https:"].includes(parsed.protocol)) {
          throw new Error();
        }
      } catch {
        setError("Please enter a valid HTTP or HTTPS URL.");
        return;
      }
    }

    setProcessing(true);
    setError("");
    setClips([]);

    const options = {
      count: Number(clipCount),
      style,
      aspect_ratio: aspectRatio,
      output_format: outputFormat,
      language,
      subtitles,
      keep_original_audio: keepAudio
    };

    try {
      let response;

      if (inputMode === "url") {
        response = await fetch(`${API_BASE}/api/clip-url`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            ...options,
            url: videoUrl.trim()
          })
        });
      } else {
        const formData = new FormData();

        formData.append("video", video);
        Object.entries(options).forEach(([key, value]) => {
          formData.append(key, String(value));
        });

        response = await fetch(`${API_BASE}/api/clip`, {
          method: "POST",
          body: formData
        });
      }

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || "Clip generation failed.");
      }

      if (!Array.isArray(data.clips) || data.clips.length === 0) {
        throw new Error("No suitable clips were generated.");
      }

      const generated = data.clips.map(clip => ({
        ...clip,
        url: getClipUrl(clip.url)
      }));

      setClips(generated);
      await loadHistory();
    } catch (err) {
      console.error("ClipEarn generation error:", err);

      if (err instanceof TypeError) {
        setError(
          "Cannot connect to ClipEarn. Start the Flask backend on port 5000."
        );
      } else {
        setError(err.message || "Something went wrong.");
      }
    } finally {
      setProcessing(false);
    }
  }

  async function deleteClip(clip) {
    if (!window.confirm("Delete this clip permanently?")) return;

    setDeletingId(clip.id);

    try {
      const response = await fetch(
        `${API_BASE}/api/clips/${encodeURIComponent(clip.id)}`,
        { method: "DELETE" }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || "Could not delete this clip.");
      }

      setMyClips(previous =>
        previous.filter(item => item.id !== clip.id)
      );

      setClips(previous =>
        previous.filter(item => item.id !== clip.id)
      );
    } catch (err) {
      alert(err.message || "Could not delete this clip.");
    } finally {
      setDeletingId(null);
    }
  }

  const selectedStyle = STYLES.find(item => item.id === style);

  const Sidebar = () => (
    <aside className={`sidebar ${mobileOpen ? "sidebar-open" : ""}`}>
      <div className="brand">
        <div className="brand-icon">
          <Scissors size={22} />
        </div>
        <span>Clip<span className="brand-light">Earn</span></span>
        <button
          className="close-menu"
          onClick={() => setMobileOpen(false)}
          aria-label="Close menu"
        >
          <X size={20} />
        </button>
      </div>

      <div className="workspace-label">YOUR WORKSPACE</div>

      <nav className="navigation">
        {navItems.map(item => (
          <button
            key={item.name}
            className={`nav-item ${page === item.name ? "active" : ""}`}
            onClick={() => navigate(item.name)}
          >
            <item.icon size={19} />
            {item.name}
          </button>
        ))}
      </nav>

      <div className="sidebar-bottom">
        <div className="help-card">
          <Sparkles size={21} />
          <strong>Your AI video studio</strong>
          <p>Turn long videos into engaging short clips with your preferred style.</p>
        </div>

        <div className="profile">
          <div className="avatar">C</div>
          <div>
            <strong>ClipEarn Studio</strong>
            <small>Personal workspace</small>
          </div>
        </div>
      </div>
    </aside>
  );

  return (
    <div className="app-shell">
      <Sidebar />

      {mobileOpen && (
        <div
          className="overlay"
          onClick={() => setMobileOpen(false)}
        />
      )}

      <main className="main">
        <header className="topbar">
          <button
            className="mobile-menu"
            onClick={() => setMobileOpen(true)}
            aria-label="Open menu"
          >
            <Menu size={21} />
          </button>

          <div className="breadcrumb">
            ClipEarn <span>/</span> {page}
          </div>

          <div className="top-actions">
            <span className="status-indicator">
              <i /> Local studio
            </span>
            <div className="avatar">C</div>
          </div>
        </header>

        <div className="content">

          {/* DASHBOARD */}
          {page === "Dashboard" && (
            <>
              <section className="welcome-row">
                <div>
                  <div className="eyebrow">YOUR PERSONAL VIDEO STUDIO</div>
                  <h1>Welcome to ClipEarn <span>✦</span></h1>
                  <p>Create, edit and manage short-form videos in one place.</p>
                </div>

                <button
                  className="primary-button"
                  onClick={() => navigate("Generate Clips")}
                >
                  <Sparkles size={17} />
                  Create new clips
                </button>
              </section>

              <section className="hero">
                <div className="hero-content">
                  <span className="hero-tag">
                    <Sparkles size={14} />
                    YOUR AI CLIPPING STUDIO
                  </span>

                  <h2>
                    Turn long videos<br />
                    into <span>great clips.</span>
                  </h2>

                  <p>
                    Add a video, choose your editing style and let ClipEarn
                    find interesting moments for short-form content.
                  </p>

                  <button
                    className="hero-button"
                    onClick={() => navigate("Generate Clips")}
                  >
                    Start creating <span>→</span>
                  </button>
                </div>

                <div className="hero-art">
                  <div className="hero-video-card">
                    <div className="hero-video-screen">
                      <Play size={35} fill="white" />
                    </div>
                    <div className="hero-caption">YOUR NEXT GREAT CLIP</div>
                    <div className="hero-wave">
                      {Array.from({ length: 22 }).map((_, index) => (
                        <i key={index} />
                      ))}
                    </div>
                  </div>

                  <div className="floating-chip">
                    <WandSparkles size={16} />
                    AI editing
                  </div>
                </div>
              </section>

              <section className="stats-grid">
                <div className="stat-card">
                  <div className="stat-top">
                    <span>Total clips created</span>
                    <Scissors size={20} />
                  </div>
                  <div className="stat-value">{myClips.length}</div>
                  <small>Saved in your studio</small>
                </div>

                <div className="stat-card">
                  <div className="stat-top">
                    <span>Editing styles</span>
                    <WandSparkles size={20} />
                  </div>
                  <div className="stat-value">{STYLES.length}</div>
                  <small>Choose your look</small>
                </div>

                <div className="stat-card">
                  <div className="stat-top">
                    <span>Aspect ratios</span>
                    <Film size={20} />
                  </div>
                  <div className="stat-value">{RATIOS.length}</div>
                  <small>Different video formats</small>
                </div>

                <div className="stat-card">
                  <div className="stat-top">
                    <span>Processing</span>
                    <Sparkles size={20} />
                  </div>
                  <div className="stat-value">Local</div>
                  <small>Runs on your computer</small>
                </div>
              </section>

              <section className="section">
                <div className="section-heading">
                  <div>
                    <h3>Start creating</h3>
                    <p>Choose what you want to do next.</p>
                  </div>
                </div>

                <div className="action-grid">
                  <button
                    className="action-card"
                    onClick={() => navigate("Generate Clips")}
                  >
                    <div className="action-icon">
                      <Sparkles size={23} />
                    </div>
                    <h3>Generate new clips</h3>
                    <p>Paste a video link or upload a file and create clips.</p>
                    <span>Open generator →</span>
                  </button>

                  <button
                    className="action-card"
                    onClick={() => navigate("My Clips")}
                  >
                    <div className="action-icon">
                      <FolderOpen size={23} />
                    </div>
                    <h3>My clips</h3>
                    <p>Preview, download and manage your saved videos.</p>
                    <span>View saved clips →</span>
                  </button>
                </div>
              </section>

              <section className="section">
                <div className="section-heading">
                  <div>
                    <h3>Recently generated</h3>
                    <p>Your latest saved clips.</p>
                  </div>
                  <button
                    className="text-button"
                    onClick={() => navigate("My Clips")}
                  >
                    View all →
                  </button>
                </div>

                {myClips.length === 0 ? (
                  <div className="empty-state compact-empty">
                    <Film size={30} />
                    <h3>Your clips will appear here</h3>
                    <p>Generate your first clip to get started.</p>
                  </div>
                ) : (
                  <div className="clip-grid">
                    {myClips.slice(0, 3).map(clip => (
                      <ClipCard
                        key={clip.id}
                        clip={clip}
                        onDelete={deleteClip}
                        deleting={deletingId === clip.id}
                      />
                    ))}
                  </div>
                )}
              </section>
            </>
          )}

          {/* GENERATE */}
          {page === "Generate Clips" && (
            <>
              <div className="page-heading">
                <div className="eyebrow">AI VIDEO GENERATOR</div>
                <h1>Create your clips</h1>
                <p>
                  Choose your source, select an editing style and generate
                  short videos.
                </p>
              </div>

              <div className="generator-layout">
                <section className="generator-panel">
                  <div className="generator-heading">
                    <div className="step-number">01</div>
                    <div>
                      <h2>Add your video</h2>
                      <p>Paste a public video URL or upload a video file.</p>
                    </div>
                  </div>

                  <div className="source-selector">
                    <button
                      type="button"
                      className={`source-option ${inputMode === "url" ? "selected" : ""}`}
                      onClick={() => {
                        setInputMode("url");
                        setError("");
                      }}
                    >
                      <ExternalLink size={17} />
                      Paste video URL
                    </button>

                    <button
                      type="button"
                      className={`source-option ${inputMode === "upload" ? "selected" : ""}`}
                      onClick={() => {
                        setInputMode("upload");
                        setError("");
                      }}
                    >
                      <Upload size={17} />
                      Upload video
                    </button>
                  </div>

                  {inputMode === "url" ? (
                    <label className="form-group">
                      Video URL
                      <input
                        type="url"
                        placeholder="https://www.youtube.com/watch?v=..."
                        value={videoUrl}
                        onChange={event => {
                          setVideoUrl(event.target.value);
                          setError("");
                        }}
                        disabled={processing}
                      />
                      <small>
                        Public YouTube, Vimeo and Twitch links are accepted
                        by the current backend when downloadable.
                      </small>
                    </label>
                  ) : (
                    <>
                      <label className="file-drop">
                        <div className="file-icon">
                          <Upload size={28} />
                        </div>
                        <strong>
                          {video ? video.name : "Choose your video"}
                        </strong>
                        <span>
                          MP4, MOV, MKV or WEBM · Maximum 2 GB
                        </span>
                        <input
                          type="file"
                          accept=".mp4,.mov,.mkv,.webm,video/*"
                          disabled={processing}
                          onChange={event => {
                            setVideo(event.target.files?.[0] || null);
                            setError("");
                            setClips([]);
                          }}
                        />
                      </label>

                      {video && (
                        <div className="selected-file">
                          <Video size={17} />
                          <span>{video.name}</span>
                          <button
                            type="button"
                            onClick={() => setVideo(null)}
                          >
                            <X size={16} />
                          </button>
                        </div>
                      )}
                    </>
                  )}

                  <div className="form-divider" />

                  <div className="generator-heading">
                    <div className="step-number">02</div>
                    <div>
                      <h2>Choose your editing style</h2>
                      <p>Select the visual treatment for your clips.</p>
                    </div>
                  </div>

                  <div className="style-grid">
                    {STYLES.map(item => (
                      <button
                        type="button"
                        key={item.id}
                        className={`style-card ${style === item.id ? "selected" : ""}`}
                        onClick={() => setStyle(item.id)}
                        disabled={processing}
                      >
                        <span className="style-emoji">{item.icon}</span>
                        <strong>{item.name}</strong>
                        <small>{item.description}</small>
                        {style === item.id && (
                          <CheckCircle2 className="style-check" size={17} />
                        )}
                      </button>
                    ))}
                  </div>

                  <div className="form-divider" />

                  <div className="generator-heading">
                    <div className="step-number">03</div>
                    <div>
                      <h2>Customize your output</h2>
                      <p>Choose how many clips and how they should look.</p>
                    </div>
                  </div>

                  <div className="settings-grid">
                    <div className="setting-group">
                      <h3>Number of clips</h3>
                      <p>How many moments should ClipEarn find?</p>
                      <div className="option-grid">
                        {COUNTS.map(count => (
                          <button
                            type="button"
                            key={count}
                            className={`option-button ${clipCount === count ? "selected" : ""}`}
                            onClick={() => setClipCount(count)}
                            disabled={processing}
                          >
                            {count}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="setting-group">
                      <h3>Aspect ratio</h3>
                      <p>Choose the shape of your exported video.</p>
                      <div className="option-grid">
                        {RATIOS.map(ratio => (
                          <button
                            type="button"
                            key={ratio}
                            className={`option-button ${aspectRatio === ratio ? "selected" : ""}`}
                            onClick={() => setAspectRatio(ratio)}
                            disabled={processing}
                          >
                            {ratio}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="setting-group">
                      <h3>Output format</h3>
                      <p>Choose your download format.</p>
                      <div className="option-grid two-options">
                        {["mp4", "mov"].map(format => (
                          <button
                            type="button"
                            key={format}
                            className={`option-button ${outputFormat === format ? "selected" : ""}`}
                            onClick={() => setOutputFormat(format)}
                            disabled={processing}
                          >
                            {format.toUpperCase()}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="setting-group">
                      <h3>Speech language</h3>
                      <p>Choose the language for transcription.</p>
                      <select
                        className="settings-select"
                        value={language}
                        onChange={event => setLanguage(event.target.value)}
                        disabled={processing}
                      >
                        {LANGUAGES.map(item => (
                          <option key={item.value} value={item.value}>
                            {item.label}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  <div className="toggle-settings">
                    <label className="toggle-row">
                      <span className="toggle-icon">
                        <Subtitles size={20} />
                      </span>
                      <span className="toggle-copy">
                        <strong>Burn subtitles into video</strong>
                        <small>Add readable captions to your clips.</small>
                      </span>
                      <input
                        type="checkbox"
                        checked={subtitles}
                        onChange={event => setSubtitles(event.target.checked)}
                        disabled={processing}
                      />
                    </label>

                    <label className="toggle-row">
                      <span className="toggle-icon">
                        <Video size={20} />
                      </span>
                      <span className="toggle-copy">
                        <strong>Keep original audio</strong>
                        <small>Retain the video's original sound.</small>
                      </span>
                      <input
                        type="checkbox"
                        checked={keepAudio}
                        onChange={event => setKeepAudio(event.target.checked)}
                        disabled={processing}
                      />
                    </label>
                  </div>

                  <div className="generation-summary">
                    <div>
                      <span>Selected style</span>
                      <strong>{selectedStyle?.name}</strong>
                    </div>
                    <div>
                      <span>Clips</span>
                      <strong>{clipCount}</strong>
                    </div>
                    <div>
                      <span>Format</span>
                      <strong>{aspectRatio}</strong>
                    </div>
                  </div>

                  {error && (
                    <div className="error-panel">
                      <AlertCircle size={19} />
                      <span>{error}</span>
                    </div>
                  )}

                  {processing && (
                    <div className="processing-panel">
                      <div className="spinner" />
                      <div>
                        <strong>ClipEarn is creating your clips...</strong>
                        <p>
                          Downloading or reading your video, transcribing
                          speech, finding highlights and exporting clips.
                          This may take several minutes.
                        </p>
                      </div>
                    </div>
                  )}

                  <button
                    className="primary-button generate-button"
                    onClick={generateClips}
                    disabled={
                      processing ||
                      (inputMode === "url" && !videoUrl.trim()) ||
                      (inputMode === "upload" && !video)
                    }
                  >
                    <Sparkles size={19} />
                    {processing ? "Generating your clips..." : "Generate AI clips"}
                  </button>

                  <p className="info-note">
                    Only process videos you own or have permission to use.
                    Processing runs locally on your computer.
                  </p>
                </section>
              </div>

              {clips.length > 0 && (
                <section className="section generated-section">
                  <div className="section-heading">
                    <div>
                      <div className="eyebrow">GENERATION COMPLETE</div>
                      <h3>Your generated clips</h3>
                      <p>{clips.length} clips were created successfully.</p>
                    </div>
                    <span className="success-tag">
                      <CheckCircle2 size={15} /> Ready
                    </span>
                  </div>

                  <div className="clip-grid">
                    {clips.map(clip => (
                      <ClipCard
                        key={clip.id}
                        clip={clip}
                        onDelete={deleteClip}
                        deleting={deletingId === clip.id}
                      />
                    ))}
                  </div>
                </section>
              )}
            </>
          )}

          {/* MY CLIPS */}
          {page === "My Clips" && (
            <>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">YOUR VIDEO LIBRARY</div>
                  <h1>My clips</h1>
                  <p>All your generated clips, saved in one place.</p>
                </div>

                <button
                  className="secondary-button"
                  onClick={loadHistory}
                  disabled={loadingHistory}
                >
                  <RefreshCw
                    size={16}
                    className={loadingHistory ? "spin-icon" : ""}
                  />
                  Refresh
                </button>
              </div>

              <div className="history-toolbar">
                <span className="history-count">
                  {myClips.length} saved clips
                </span>
                <button
                  className="primary-button small-button"
                  onClick={() => navigate("Generate Clips")}
                >
                  <Sparkles size={16} />
                  Generate more
                </button>
              </div>

              {loadingHistory && myClips.length === 0 ? (
                <div className="empty-state">
                  <div className="spinner" />
                  <h3>Loading your clips...</h3>
                </div>
              ) : myClips.length === 0 ? (
                <div className="empty-state">
                  <FolderOpen size={36} />
                  <h3>No clips yet</h3>
                  <p>Your generated videos will be saved here.</p>
                  <button
                    className="primary-button"
                    onClick={() => navigate("Generate Clips")}
                  >
                    <Sparkles size={17} />
                    Create your first clip
                  </button>
                </div>
              ) : (
                <div className="clip-grid">
                  {myClips.map(clip => (
                    <ClipCard
                      key={clip.id}
                      clip={clip}
                      onDelete={deleteClip}
                      deleting={deletingId === clip.id}
                    />
                  ))}
                </div>
              )}
            </>
          )}

        </div>
      </main>
    </div>
  );
}

function ClipCard({ clip, onDelete, deleting }) {
  const videoUrl = getClipUrl(clip.url);

  return (
    <article className="clip-card">
      <div className="clip-card-video">
        <video
          src={videoUrl}
          controls
          playsInline
          preload="metadata"
        />
      </div>

      <div className="clip-card-body">
        <div className="clip-card-top">
          <span className="clip-label">
            <CheckCircle2 size={13} /> GENERATED
          </span>
          {clip.score !== undefined && (
            <span className="score-label">
              Score {Math.round(clip.score)}
            </span>
          )}
        </div>

        <h3>{clip.title || "AI generated clip"}</h3>

        <p className="clip-transcript">
          {shortText(clip.transcript || clip.description)}
        </p>

        <div className="clip-details">
          <span><Clock size={13} /> {formatDuration(clip.duration)}</span>
          <span><Film size={13} /> {clip.aspect_ratio || "9:16"}</span>
          <span>{clip.format || "MP4"}</span>
        </div>

        {clip.style && (
          <div className="clip-style">
            {clip.style.replaceAll("-", " ")}
          </div>
        )}

        {clip.hashtags?.length > 0 && (
          <div className="hashtags">
            {clip.hashtags.map(tag => (
              <span key={tag}>{tag}</span>
            ))}
          </div>
        )}

        <div className="clip-actions">
          <a
            className="download-button"
            href={videoUrl}
            download={`clipearn-${clip.id}.${(clip.format || "mp4").toLowerCase()}`}
          >
            <Download size={16} />
            Download
          </a>

          <button
            className="delete-button"
            onClick={() => onDelete(clip)}
            disabled={deleting}
            title="Delete clip"
          >
            {deleting ? (
              <RefreshCw size={17} />
            ) : (
              <Trash2 size={17} />
            )}
          </button>
        </div>
      </div>
    </article>
  );
}

export default App;
