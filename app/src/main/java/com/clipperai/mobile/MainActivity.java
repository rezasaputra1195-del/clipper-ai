package com.clipperai.mobile;

import android.content.ContentValues;
import android.database.Cursor;
import android.media.MediaMetadataRetriever;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.ComponentActivity;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.contract.ActivityResultContracts;
import androidx.annotation.OptIn;
import androidx.media3.common.MediaItem;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.transformer.ExportException;
import androidx.media3.transformer.ExportResult;
import androidx.media3.transformer.Transformer;

import java.io.File;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.Locale;

@OptIn(markerClass = UnstableApi.class)
public class MainActivity extends ComponentActivity {
    private Uri videoUri;
    private long videoDurationMs;
    private TextView status;
    private EditText startInput;
    private EditText durationInput;
    private Button exportButton;
    private File outputFile;
    private Transformer transformer;

    private final ActivityResultLauncher<String[]> videoPicker =
            registerForActivityResult(new ActivityResultContracts.OpenDocument(), uri -> {
                if (uri == null) return;
                videoUri = uri;
                try {
                    getContentResolver().takePersistableUriPermission(
                            uri, android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION);
                } catch (SecurityException ignored) { }
                readVideoInfo(uri);
            });

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        buildScreen();
    }

    private void buildScreen() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(28, 36, 28, 28);
        root.setBackgroundColor(0xFFF7F8FA);

        TextView title = new TextView(this);
        title.setText("Clipper AI");
        title.setTextSize(30);
        title.setTextColor(0xFF14213D);
        root.addView(title);

        TextView intro = new TextView(this);
        intro.setText("Potong video langsung di HP. File diproses di perangkat dan hasil MP4 disimpan ke folder Movies/ClipperAI.");
        intro.setTextSize(15);
        intro.setPadding(0, 12, 0, 20);
        root.addView(intro);

        Button chooseButton = new Button(this);
        chooseButton.setText("Pilih video");
        chooseButton.setOnClickListener(v -> videoPicker.launch(new String[]{"video/*"}));
        root.addView(chooseButton);

        status = new TextView(this);
        status.setText("Belum ada video dipilih.");
        status.setTextSize(14);
        status.setPadding(0, 16, 0, 16);
        root.addView(status);

        startInput = new EditText(this);
        startInput.setSingleLine(true);
        startInput.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        startInput.setHint("Mulai dari detik (contoh: 0)");
        startInput.setText("0");
        root.addView(startInput, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        durationInput = new EditText(this);
        durationInput.setSingleLine(true);
        durationInput.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        durationInput.setHint("Durasi klip 15–600 detik");
        durationInput.setText("30");
        root.addView(durationInput, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        exportButton = new Button(this);
        exportButton.setText("Buat klip MP4");
        exportButton.setEnabled(false);
        exportButton.setOnClickListener(v -> exportClip());
        root.addView(exportButton);

        TextView note = new TextView(this);
        note.setText("Tahap awal: pemilihan video, pengaturan awal/durasi, dan ekspor satu klip MP4. Fitur klip otomatis, subtitle, rasio, dan analisis AI belum tersedia di APK ini.");
        note.setTextSize(12);
        note.setPadding(0, 18, 0, 0);
        root.addView(note);

        setContentView(root);
    }

    private void readVideoInfo(Uri uri) {
        MediaMetadataRetriever retriever = new MediaMetadataRetriever();
        try {
            retriever.setDataSource(this, uri);
            String raw = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION);
            videoDurationMs = raw == null ? 0 : Long.parseLong(raw);
            String name = "Video dipilih";
            try (Cursor cursor = getContentResolver().query(uri,
                    new String[]{MediaStore.MediaColumns.DISPLAY_NAME}, null, null, null)) {
                if (cursor != null && cursor.moveToFirst()) name = cursor.getString(0);
            }
            status.setText(String.format(Locale.getDefault(),
                    "%s\nDurasi: %.1f menit", name, videoDurationMs / 60000.0));
            exportButton.setEnabled(videoDurationMs > 0);
        } catch (Exception e) {
            status.setText("Tidak dapat membaca video ini. Coba pilih file MP4 lain.");
            exportButton.setEnabled(false);
        } finally {
            try { retriever.release(); } catch (Exception ignored) { }
        }
    }

    private void exportClip() {
        if (videoUri == null) return;
        try {
            long startSeconds = Long.parseLong(startInput.getText().toString().trim());
            long clipSeconds = Long.parseLong(durationInput.getText().toString().trim());
            long endSeconds = startSeconds + clipSeconds;
            if (clipSeconds < 15 || clipSeconds > 600) {
                toast("Durasi klip harus 15 sampai 600 detik.");
                return;
            }
            if (startSeconds < 0 || endSeconds * 1000L > videoDurationMs) {
                toast("Rentang klip melebihi durasi video.");
                return;
            }

            exportButton.setEnabled(false);
            status.setText("Sedang memproses video… jangan tutup aplikasi.");
            outputFile = new File(getCacheDir(), "clipper-ai-output.mp4");
            if (outputFile.exists()) outputFile.delete();

            MediaItem item = new MediaItem.Builder()
                    .setUri(videoUri)
                    .setClippingConfiguration(new MediaItem.ClippingConfiguration.Builder()
                            .setStartPositionMs(startSeconds * 1000L)
                            .setEndPositionMs(endSeconds * 1000L)
                            .build())
                    .build();

            transformer = new Transformer.Builder(this)
                    .addListener(new Transformer.Listener() {
                        @Override
                        public void onCompleted(androidx.media3.transformer.Composition composition,
                                                ExportResult exportResult) {
                            runOnUiThread(() -> saveExport());
                        }

                        @Override
                        public void onError(androidx.media3.transformer.Composition composition,
                                            ExportResult exportResult,
                                            ExportException exportException) {
                            runOnUiThread(() -> {
                                exportButton.setEnabled(true);
                                status.setText("Ekspor gagal: " + exportException.getMessage());
                            });
                        }
                    }).build();
            transformer.start(item, outputFile.getAbsolutePath());
        } catch (NumberFormatException e) {
            toast("Isi angka mulai dan durasi klip.");
        } catch (Exception e) {
            exportButton.setEnabled(true);
            status.setText("Tidak dapat memulai ekspor: " + e.getMessage());
        }
    }

    private void saveExport() {
        if (outputFile == null || !outputFile.exists()) {
            exportButton.setEnabled(true);
            status.setText("File hasil tidak ditemukan.");
            return;
        }
        String filename = "ClipperAI_" + System.currentTimeMillis() + ".mp4";
        ContentValues values = new ContentValues();
        values.put(MediaStore.Video.Media.DISPLAY_NAME, filename);
        values.put(MediaStore.Video.Media.MIME_TYPE, "video/mp4");
        values.put(MediaStore.Video.Media.RELATIVE_PATH, "Movies/ClipperAI");
        values.put(MediaStore.Video.Media.IS_PENDING, 1);
        Uri savedUri = getContentResolver().insert(
                MediaStore.Video.Media.EXTERNAL_CONTENT_URI, values);
        try {
            if (savedUri == null) throw new IllegalStateException("Tidak bisa membuat file tujuan.");
            try (InputStream in = new java.io.FileInputStream(outputFile);
                 OutputStream out = getContentResolver().openOutputStream(savedUri)) {
                if (out == null) throw new IllegalStateException("Tidak bisa menyimpan file.");
                byte[] buffer = new byte[1024 * 1024];
                int count;
                while ((count = in.read(buffer)) != -1) out.write(buffer, 0, count);
            }
            ContentValues ready = new ContentValues();
            ready.put(MediaStore.Video.Media.IS_PENDING, 0);
            getContentResolver().update(savedUri, ready, null, null);
            status.setText("Selesai! Video tersimpan di Movies/ClipperAI.");
        } catch (Exception e) {
            if (savedUri != null) getContentResolver().delete(savedUri, null, null);
            status.setText("Gagal menyimpan hasil: " + e.getMessage());
        } finally {
            exportButton.setEnabled(true);
        }
    }

    private void toast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }
}
