import os
import re
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("TkAgg")  # Must be set before importing pyplot on macOS
import matplotlib.pyplot as plt
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


def compute_kymo(angles_csv, calcium_csv, end_frame=None):
    """
    Load curvature angles and calcium data,
    compute curvature kymograph while preserving missing regions.
    """
    # =========================
    # LOAD ANGLE DATA
    # =========================
    T = pd.read_csv(angles_csv)

    ang_cols = [
        col for col in T.columns
        if str(col).startswith('angle_seg')
    ]

    # Extract segment indices
    seg_numbers = []
    for col in ang_cols:
        match = re.search(r'angle_seg_(-?\d+)', col)
        if match:
            seg_numbers.append(int(match.group(1)))
        else:
            seg_numbers.append(-999)

    # Sort columns spatially
    ord_idx = np.argsort(seg_numbers)
    segIdx = np.array(seg_numbers)[ord_idx]
    ang_cols_sorted = [ang_cols[i] for i in ord_idx]

    # =========================
    # IMPORTANT: DO NOT INTERPOLATE
    # =========================
    ang = T[ang_cols_sorted].values.astype(float)
    framesA = T['frame'].values

    # =========================
    # UNWRAP ANGLES
    # =========================
    angU = np.full_like(ang, np.nan)
    for i in range(ang.shape[0]):
        row = ang[i]
        valid = np.isfinite(row)
        if np.sum(valid) > 3:
            unwrapped = np.unwrap(row[valid])
            angU[i, valid] = unwrapped

    angS = angU

    # =========================
    # COMPUTE CURVATURE
    # =========================
    K = np.diff(angS, axis=1).T
    segIdx = segIdx[:-1]

    # =========================
    # LOAD CALCIUM DATA
    # =========================
    C = pd.read_csv(calcium_csv)
    framesC = np.arange(len(C))

    G_all = C['Green_Intensity'].values
    R_all = C['Red_Intensity'].values

    # =========================
    # ALIGN FRAMES
    # =========================
    frames, ia, ic = np.intersect1d(
        framesA,
        framesC,
        return_indices=True
    )

    if end_frame is not None:
        keep = frames <= end_frame
        frames = frames[keep]
        ia = ia[keep]
        ic = ic[keep]

    K = K[:, ia]
    G = G_all[ic]
    R = R_all[ic]

    return K, segIdx, G, R, frames


def _make_tooltip(ax):
    """Create a hidden floating tooltip annotation on an axis."""
    annot = ax.annotate(
        "",
        xy=(0, 0),
        xytext=(15, 15),
        textcoords="offset points",
        bbox=dict(boxstyle="round,pad=0.4", fc="#FFFDE7", ec="#333333", alpha=0.95),
        fontsize=9,
        zorder=100,
    )
    annot.set_visible(False)
    return annot


def _position_tooltip(annot, ax, x, y, text):
    """Update tooltip text and flip its offset near plot edges so it stays visible."""
    xlim = ax.get_xlim()
    ylim = ax.get_ylim()
    x_mid = 0.5 * (xlim[0] + xlim[1])
    y_mid = 0.5 * (ylim[0] + ylim[1])

    x_off = -15 if x > x_mid else 15
    y_off = -15 if y > y_mid else 15
    ha = "right" if x > x_mid else "left"
    va = "top" if y > y_mid else "bottom"

    annot.xy = (x, y)
    annot.set_position((x_off, y_off))
    annot.set_ha(ha)
    annot.set_va(va)
    annot.set_text(text)
    annot.set_visible(True)


def create_all_plots(angles_csv, calcium_csv, raw_csv, output_dir=None, end_frame=None):
    K, segIdx, G, R, frames = compute_kymo(angles_csv, calcium_csv, end_frame=end_frame)

    df = pd.read_csv(raw_csv)
    if end_frame is not None:
        df = df[df.index <= end_frame].copy()
    if 'Red_Intensity' not in df.columns or 'Green_Intensity' not in df.columns:
        raise ValueError('Required intensity columns are missing from the CSV.')

    recording_name = os.path.basename(calcium_csv).replace('.csv', '')
    raw_name = os.path.basename(raw_csv).replace('.csv', '')

    fig = plt.figure(figsize=(14, 24), constrained_layout=True)
    gs = fig.add_gridspec(4, 1, height_ratios=[2.5, 1.2, 1.2, 1.2])

    ax1 = fig.add_subplot(gs[0, 0])
    ax2 = fig.add_subplot(gs[1, 0], sharex=ax1)
    ax3 = fig.add_subplot(gs[2, 0], sharex=ax1)
    ax4 = fig.add_subplot(gs[3, 0])

    fig.suptitle(f"Recording: {recording_name} | Raw data: {raw_name}", fontsize=18, fontweight='bold')

    # --- Plot 1: Curvature Kymograph ---
    K_masked = np.ma.masked_invalid(K)
    valid_vals = np.abs(K[np.isfinite(K)])
    if len(valid_vals) == 0:
        vmax = 1
    else:
        vmax = np.percentile(valid_vals, 95)
        if vmax == 0:
            vmax = 1

    cmap = plt.cm.coolwarm.copy()
    cmap.set_bad(color='white')

    im = ax1.imshow(
        K_masked,
        aspect='auto',
        cmap=cmap,
        origin='lower',
        interpolation='none',
        extent=[frames[0], frames[-1], segIdx[0], segIdx[-1]],
        vmin=-vmax,
        vmax=vmax,
    )

    ax1.set_xlim(frames[0], frames[-1])
    ax1.set_ylabel('Segment Index')
    ax1.set_title('Curvature Kymograph (Horizontal Stripes = Segments)')

    cb = fig.colorbar(im, ax=ax1, orientation='vertical', fraction=0.04, pad=0.02)
    cb.set_label('Curvature')

    # --- Plot 2: Z-scored Calcium ---
    G_z = (G - np.nanmean(G)) / np.nanstd(G)
    R_z = (R - np.nanmean(R)) / np.nanstd(R)
    ax2.plot(frames, G_z, color='green', label='Z-scored GCaMP (GFP)', linewidth=1.5)
    ax2.plot(frames, R_z, color='red', label='Z-scored RFP', linewidth=1.5)
    ax2.set_xlabel('Frame')
    ax2.set_ylabel('Z-score Intensity')
    ax2.set_title('Z-score Normalized Aligned Calcium Traces')
    ax2.legend(loc='upper right')

    # --- Plot 3: Raw Red and Green (Dual Axis) ---
    ax3_red = ax3
    ax3_green = ax3.twinx()

    red_line, = ax3_red.plot(df.index, df['Red_Intensity'], color='red', alpha=0.7, label='Raw Red Signal (RFP)')
    green_line, = ax3_green.plot(df.index, df['Green_Intensity'], color='green', alpha=0.7, label='Raw Green Signal (GFP)')

    ax3_red.set_xlabel('Data Point Index')
    ax3_red.set_ylabel('Red Signal Intensity (RFP)', color='red')
    ax3_green.set_ylabel('Green Signal Intensity (GFP)', color='green')
    ax3_red.set_title('Raw Red and Green Signals (Separate Scales)')

    ax3_red.tick_params(axis='y', colors='red')
    ax3_green.tick_params(axis='y', colors='green')
    ax3_red.legend([red_line, green_line], ['Raw Red Signal (RFP)', 'Raw Green Signal (GFP)'], loc='upper right')

    # --- Plot 4: GFP vs RFP Correlation ---
    ax4.scatter(df['Green_Intensity'], df['Red_Intensity'], color='blue', alpha=0.4, s=18)
    ax4.set_xlabel('Green Signal (GFP Intensity)')
    ax4.set_ylabel('Red Signal (RFP Intensity)')
    ax4.set_title('Raw GFP vs RFP Signal Correlation')

    # Save clean PNG before showing interactive tooltips
    if output_dir is not None:
        os.makedirs(output_dir, exist_ok=True)
        base_name = f"new_combined_plots_{os.path.splitext(os.path.basename(raw_csv))[0]}"
        save_path = os.path.join(output_dir, f"{base_name}.png")
        fig.savefig(save_path, dpi=200, bbox_inches='tight')
        print(f"Saved combined plot to {save_path}")

    # =========================
    # INTERACTIVE HOVER TOOLTIPS
    # =========================
    annot1 = _make_tooltip(ax1)
    annot2 = _make_tooltip(ax2)
    annot3 = _make_tooltip(ax3_green)  # twinx sits on top and receives mouse events
    annot4 = _make_tooltip(ax4)
    all_annots = [annot1, annot2, annot3, annot4]

    raw_idx = df.index.to_numpy()
    raw_g = df['Green_Intensity'].to_numpy(dtype=float)
    raw_r = df['Red_Intensity'].to_numpy(dtype=float)

    def on_hover(event):
        if event.inaxes is None or event.xdata is None or event.ydata is None:
            changed = False
            for a in all_annots:
                if a.get_visible():
                    a.set_visible(False)
                    changed = True
            if changed:
                fig.canvas.draw_idle()
            return

        for a in all_annots:
            a.set_visible(False)

        if event.inaxes == ax1:
            col = int(np.argmin(np.abs(frames - event.xdata)))
            row = int(np.argmin(np.abs(segIdx - event.ydata)))
            val = K[row, col]
            val_str = f"{val:.4f}" if np.isfinite(val) else "NaN"
            text = f"Frame: {frames[col]}\nSegment: {segIdx[row]}\nCurvature: {val_str}"
            _position_tooltip(annot1, ax1, event.xdata, event.ydata, text)

        elif event.inaxes == ax2:
            idx = int(np.argmin(np.abs(frames - event.xdata)))
            text = f"Frame: {frames[idx]}\nZ-GFP: {G_z[idx]:.3f}\nZ-RFP: {R_z[idx]:.3f}"
            _position_tooltip(annot2, ax2, frames[idx], event.ydata, text)

        elif event.inaxes in (ax3_red, ax3_green):
            pos = int(np.argmin(np.abs(raw_idx - event.xdata)))
            text = f"Index: {raw_idx[pos]}\nGFP: {raw_g[pos]:.2f}\nRFP: {raw_r[pos]:.2f}"
            _position_tooltip(annot3, ax3_green, raw_idx[pos], event.ydata, text)

        elif event.inaxes == ax4:
            x_span = max(abs(ax4.get_xlim()[1] - ax4.get_xlim()[0]), 1e-9)
            y_span = max(abs(ax4.get_ylim()[1] - ax4.get_ylim()[0]), 1e-9)
            dist = ((raw_g - event.xdata) / x_span) ** 2 + ((raw_r - event.ydata) / y_span) ** 2
            pos = int(np.nanargmin(dist))
            text = f"Index: {raw_idx[pos]}\nGFP (x): {raw_g[pos]:.2f}\nRFP (y): {raw_r[pos]:.2f}"
            _position_tooltip(annot4, ax4, raw_g[pos], raw_r[pos], text)

        fig.canvas.draw_idle()

    fig.canvas.mpl_connect("motion_notify_event", on_hover)
    plt.show()


# =========================
# GUI SETUP
# =========================
def select_angles_file():
    path = filedialog.askopenfilename(
        title="Select Angles CSV",
        filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")],
    )
    if path:
        angles_entry.delete(0, tk.END)
        angles_entry.insert(0, path)


def select_calcium_file():
    path = filedialog.askopenfilename(
        title="Select Calcium CSV",
        filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")],
    )
    if path:
        calcium_entry.delete(0, tk.END)
        calcium_entry.insert(0, path)


def run_plot():
    angles_csv = angles_entry.get().strip()
    calcium_csv = calcium_entry.get().strip()
    end_frame_str = end_frame_entry.get().strip()

    if not os.path.exists(angles_csv) or not os.path.exists(calcium_csv):
        messagebox.showerror("Error", "Please select valid CSV files for both Angles and Calcium data.")
        return

    end_frame = None
    if end_frame_str:
        try:
            end_frame = int(end_frame_str)
        except ValueError:
            messagebox.showerror("Error", "End Frame must be an integer.")
            return

    output_dir = os.path.join('data', 'plots_combined')

    try:
        create_all_plots(angles_csv, calcium_csv, calcium_csv, output_dir=output_dir, end_frame=end_frame)
    except Exception as e:
        messagebox.showerror("Error", f"An error occurred while plotting:\n{str(e)}")


if __name__ == '__main__':
    root = tk.Tk()
    root.title("Curvature & Calcium Plotter")
    root.resizable(False, False)

    main_frame = ttk.Frame(root, padding=16)
    main_frame.pack(fill="both", expand=True)

    # Angles File
    ttk.Label(main_frame, text="Angles CSV:").grid(row=0, column=0, padx=8, pady=8, sticky="e")
    angles_entry = ttk.Entry(main_frame, width=42)
    angles_entry.grid(row=0, column=1, padx=8, pady=8)
    ttk.Button(main_frame, text="Browse...", command=select_angles_file).grid(row=0, column=2, padx=8, pady=8)

    # Calcium File
    ttk.Label(main_frame, text="Calcium CSV:").grid(row=1, column=0, padx=8, pady=8, sticky="e")
    calcium_entry = ttk.Entry(main_frame, width=42)
    calcium_entry.grid(row=1, column=1, padx=8, pady=8)
    ttk.Button(main_frame, text="Browse...", command=select_calcium_file).grid(row=1, column=2, padx=8, pady=8)

    # End Frame
    ttk.Label(main_frame, text="End Frame (optional):").grid(row=2, column=0, padx=8, pady=8, sticky="e")
    end_frame_entry = ttk.Entry(main_frame, width=15)
    end_frame_entry.grid(row=2, column=1, sticky="w", padx=8, pady=8)

    # Plot Button
    plot_btn = ttk.Button(main_frame, text="Generate Plots", command=run_plot)
    plot_btn.grid(row=3, column=0, columnspan=3, pady=(14, 4))

    # Auto-size, center on screen, and bring to front on macOS
    root.update_idletasks()
    w = root.winfo_reqwidth()
    h = root.winfo_reqheight()
    x = (root.winfo_screenwidth() // 2) - (w // 2)
    y = (root.winfo_screenheight() // 2) - (h // 2)
    root.geometry(f"{w}x{h}+{x}+{y}")
    root.lift()
    root.attributes("-topmost", True)
    root.after_idle(root.attributes, "-topmost", False)

    root.mainloop()