package io.github.migl06.foliowarden;

import android.os.ParcelFileDescriptor;

import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** A text for the other process of the app. A Binder message ends at about 1 MB, so it only carries the end of a pipe. */
final class PipeText {
    private PipeText() {}

    static final int MOST = 32_000_000;      // bytes; what a page answers must not fill the memory of the app
    static final ExecutorService IO = Executors.newCachedThreadPool();

    /** The caller hands the pipe over and then closes its own copy. If nobody reads, writing ends with that. */
    static ParcelFileDescriptor write(String text) throws IOException {
        ParcelFileDescriptor[] ends = ParcelFileDescriptor.createPipe();
        IO.execute(() -> {
            try (DataOutputStream out = new DataOutputStream(new BufferedOutputStream(new ParcelFileDescriptor.AutoCloseOutputStream(ends[1])))) {
                byte[] all = text.getBytes(StandardCharsets.UTF_8);
                out.writeInt(all.length);
                if (all.length <= MOST) out.write(all);
            } catch (IOException ignored) { /* the other process is gone */ }
        });
        return ends[0];
    }

    /** Throws if the writer died in between: half a text is never taken for a whole one. */
    static String read(ParcelFileDescriptor end) throws IOException {
        try (DataInputStream in = new DataInputStream(new ParcelFileDescriptor.AutoCloseInputStream(end))) {
            int length = in.readInt();
            if (length < 0 || length > MOST) throw new IOException("too big");
            byte[] all = new byte[length];
            in.readFully(all);
            return new String(all, StandardCharsets.UTF_8);
        }
    }

    static void close(ParcelFileDescriptor end) {
        try { if (end != null) end.close(); } catch (IOException ignored) { /* nothing left to do */ }
    }
}
