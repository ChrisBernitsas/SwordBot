import java.lang.instrument.ClassFileTransformer;
import java.lang.instrument.Instrumentation;
import java.security.ProtectionDomain;

import jdk.internal.org.objectweb.asm.ClassReader;
import jdk.internal.org.objectweb.asm.ClassVisitor;
import jdk.internal.org.objectweb.asm.ClassWriter;
import jdk.internal.org.objectweb.asm.MethodVisitor;
import jdk.internal.org.objectweb.asm.Opcodes;

/** Observation hooks for the pinned vanilla 1.8.9 dedicated server JAR. */
public final class DuelTraceAgent implements Opcodes {
    static String path;

    public static void premain(String tracePath, Instrumentation instrumentation) {
        path = tracePath;
        instrumentation.addTransformer(new Hooks());
    }

    private static final class Hooks implements ClassFileTransformer {
        @Override
        public byte[] transform(ClassLoader loader, final String owner, Class<?> redefining,
                                ProtectionDomain protection, byte[] bytes) {
            if (!owner.equals("lm") && !owner.equals("lf")
                    && !owner.equals("net/minecraft/server/MinecraftServer")) return null;
            ClassReader reader = new ClassReader(bytes);
            ClassWriter writer = new ClassWriter(reader, ClassWriter.COMPUTE_MAXS);
            reader.accept(new ClassVisitor(ASM5, writer) {
                @Override
                public MethodVisitor visitMethod(int flags, String name, String desc,
                                                 String signature, String[] exceptions) {
                    MethodVisitor method = super.visitMethod(flags, name, desc, signature, exceptions);
                    if (owner.equals("net/minecraft/server/MinecraftServer") && name.equals("A")
                            && desc.equals("()V")) return phase(method, "tick", "L" + owner + ";");
                    if (owner.equals("net/minecraft/server/MinecraftServer") && name.equals("t")
                            && desc.equals("()V")) return new MethodVisitor(ASM5, method) {
                        @Override public void visitCode() {
                            super.visitCode();
                            mv.visitVarInsn(ALOAD, 0);
                            mv.visitMethodInsn(INVOKESTATIC, "DuelTrace", "shutdownRounds",
                                    "(Lnet/minecraft/server/MinecraftServer;)V", false);
                        }
                    };
                    if (owner.equals("lf") && name.equals("l") && desc.equals("()V"))
                        return phase(method, "living", "Llf;");
                    if (owner.equals("lf") && name.equals("a") && desc.equals("(Low;F)Z"))
                        return damage(method);
                    if (owner.equals("lm") && name.equals("a")) {
                        switch (desc) {
                            case "(Lff;)V": return handler(method, true);
                            case "(Lin;)V": case "(Lip;)V": case "(Lis;)V": case "(Lir;)V":
                            case "(Lja;)V": case "(Liv;)V": return handler(method, false);
                            default: break;
                        }
                    }
                    return method;
                }
            }, 0);
            return writer.toByteArray();
        }
    }

    private static MethodVisitor phase(MethodVisitor method, final String kind, final String receiver) {
        return new MethodVisitor(ASM5, method) {
            private void log(String suffix) {
                mv.visitVarInsn(ALOAD, 0);
                mv.visitMethodInsn(INVOKESTATIC, "DuelTrace", kind + suffix, "(" + receiver + ")V", false);
            }
            @Override public void visitCode() { super.visitCode(); log("Begin"); }
            @Override public void visitInsn(int opcode) {
                if (opcode == RETURN) log("End");
                super.visitInsn(opcode);
            }
        };
    }

    private static MethodVisitor handler(MethodVisitor method, final boolean outbound) {
        return new MethodVisitor(ASM5, method) {
            private void log(String hook) {
                mv.visitVarInsn(ALOAD, 0);
                mv.visitVarInsn(ALOAD, 1);
                mv.visitMethodInsn(INVOKESTATIC, "DuelTrace", hook, "(Llm;Lff;)V", false);
            }
            @Override public void visitCode() {
                super.visitCode();
                if (outbound) log("outbound");
            }
            @Override public void visitMethodInsn(int opcode, String owner, String name, String desc,
                                                  boolean itf) {
                super.visitMethodInsn(opcode, owner, name, desc, itf);
                // PacketThreadUtil throws on the network thread after queuing the packet.
                if (!outbound && owner.equals("fh") && desc.equals("(Lff;Lep;Lod;)V")) log("packetBegin");
            }
            @Override public void visitInsn(int opcode) {
                if (!outbound && opcode == RETURN) log("packetEnd");
                super.visitInsn(opcode);
            }
        };
    }

    private static MethodVisitor damage(MethodVisitor method) {
        return new MethodVisitor(ASM5, method) {
            @Override public void visitCode() {
                super.visitCode();
                mv.visitVarInsn(ALOAD, 0);
                mv.visitVarInsn(ALOAD, 1);
                mv.visitVarInsn(FLOAD, 2);
                mv.visitMethodInsn(INVOKESTATIC, "DuelTrace", "damageBegin", "(Llf;Low;F)V", false);
            }
            @Override public void visitInsn(int opcode) {
                if (opcode == IRETURN) {
                    mv.visitInsn(DUP);
                    mv.visitVarInsn(ALOAD, 0);
                    mv.visitVarInsn(ALOAD, 1);
                    mv.visitMethodInsn(INVOKESTATIC, "DuelTrace", "damageEnd", "(ZLlf;Low;)V", false);
                }
                super.visitInsn(opcode);
            }
        };
    }
}
