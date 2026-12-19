using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Veyl.Generated;
using Veyl.Runtime;
using demo.types;

// The C# SDK accepts an application-owned IVeylDataHost. Resolve only the
// public ABI operations exercised by this fixture, with real mounted handles.
sealed class Host : IVeylDataHost
{
    [StructLayout(LayoutKind.Sequential)]
    private struct Bytes { public IntPtr Ptr; public nuint Length; }
    [StructLayout(LayoutKind.Sequential)]
    private struct Callback
    {
        public uint Size, Reserved;
        public IntPtr Fn, Context, Extra, Drop;
    }
    private delegate int Create(IntPtr desc, out ulong app);
    private delegate int Window(ulong app, IntPtr desc, out ulong handle);
    private delegate int Load(ulong app, Bytes bytes, out ulong handle);
    private delegate int Find(ulong bundle, Bytes name, ulong hash, out ulong handle);
    private delegate int MountFn(ulong window, ulong component, IntPtr desc, out ulong handle);
    private delegate int Release(ulong handle);
    private delegate int Pump(ulong app, uint timeout, out uint flags);
    private delegate int Read(ulong inst, uint slot, out long value, out ulong revision);
    private delegate int EventFn(IntPtr context, IntPtr extra, IntPtr payload);
    private delegate void DropFn(IntPtr context, IntPtr extra);
    private delegate int On(ulong inst, uint id, ref Callback callback, out ulong sub);
    private delegate int Activate(ulong inst, Bytes text);
    private delegate int Count(out ulong count);

    private readonly IntPtr engine, fw, debug;
    private ulong instance;
    public VeylData Data { get; }

    private static T Fn<T>(IntPtr table, int index) where T : Delegate
        => Marshal.GetDelegateForFunctionPointer<T>(Marshal.ReadIntPtr(table, 24 + IntPtr.Size * index));

    private static void Check(int status)
    {
        if (status != 0) throw new VeylException(unchecked((uint)status), $"Status {status}");
    }

    private static void Require(bool value, [System.Runtime.CompilerServices.CallerLineNumber] int line = 0)
    {
        if (!value) throw new Exception($"Failed at line {line}");
    }

    private Host(VeylData.GetApi get)
    {
        Check(get(1, 1, 136, out engine));
        Check(get(2, 1, 192, out fw));
        Check(get(3, 1, 48, out debug));
        Data = new VeylData(get);
    }

    public VeylComponent FindComponent(VeylBundle bundle, string name, ulong hash)
    {
        var text = Marshal.StringToCoTaskMemUTF8(name);
        try
        {
            var bytes = new Bytes { Ptr = text, Length = (nuint)Encoding.UTF8.GetByteCount(name) };
            Check(Fn<Find>(fw, 2)(bundle.Handle, bytes, hash, out var comp));
            return new VeylComponent(comp);
        }
        finally { Marshal.FreeCoTaskMem(text); }
    }

    public ulong Mount(VeylWindow window, VeylComponent component)
    {
        Check(Fn<MountFn>(fw, 3)(window.Handle, component.Handle, IntPtr.Zero, out instance));
        return instance;
    }

    public void Unmount(ulong handle)
    {
        Require(handle == instance);
        Check(Fn<Release>(fw, 4)(handle));
        try
        {
            Data.ReadCells(handle, Parent.Slot_users, Parent.InterfaceHash, 4, 0, 1);
            throw new Exception("Read of unmounted rows succeeded");
        }
        catch (VeylException e) when (e.StatusCode == unchecked((uint)-2)) { }
        Check(Fn<Release>(engine, 1)(handle));
        instance = 0;
    }

    public long GetI64(ulong handle, uint slot)
    {
        Check(Fn<Read>(fw, 11)(handle, slot, out long value, out _));
        return value;
    }

    // Fail if the generated code selects an unexpected scalar API.
    public void SetI64(ulong handle, uint slot, long value) => throw new NotSupportedException();
    public bool GetBool(ulong handle, uint slot) => throw new NotSupportedException();
    public void SetBool(ulong handle, uint slot, bool value) => throw new NotSupportedException();
    public double GetF64(ulong handle, uint slot) => throw new NotSupportedException();
    public void SetF64(ulong handle, uint slot, double value) => throw new NotSupportedException();
    public string GetString(ulong handle, uint slot) => throw new NotSupportedException();
    public void SetString(ulong handle, uint slot, string value) => throw new NotSupportedException();
    public void SetTheme(ulong handle, uint index, byte mode) => throw new NotSupportedException();

    private int Click()
    {
        var label = Marshal.StringToCoTaskMemUTF8("Display");
        try { return Fn<Activate>(debug, 2)(instance, new Bytes { Ptr = label, Length = 7 }); }
        finally { Marshal.FreeCoTaskMem(label); }
    }

    private void Exercise(Parent parent, ulong app)
    {
        var row = new User(701, null, Role.guest, "First");
        Require(parent.Set_user(row, 1) == 2 && parent.Clear_user(2) == 3);
        Require(parent.Get_user() == (null, 3UL));
        Require(parent.Set_users(new[] {row}) == 2);
        row = row with {email = "user@example.org", role = Role.editor, label = "Display"};
        try
        {
            parent.Upsert_users(row, 1);
            throw new Exception("Stale revision accepted");
        }
        catch (VeylException e) when (e.StatusCode == unchecked((uint)-18)) { }
        Require(parent.Upsert_users(row, 2) == 3);
        var page = parent.Read_users(0, 1, 3);
        Require(page.TotalRows == 1 && page.Rows.Length == 1 && page.Rows[0] == row);

        Parent.navigated_Args? received = null;
        int calls = 0, drops = 0;
        EventFn callback = (_, _, ptr) => {
            try { received = Parent.DecodeEvent_navigated(ptr); ++calls; return 0; }
            catch { return -11; }  // No managed exception crosses the ABI.
        };
        DropFn drop = (_, _) => ++drops;
        var cb = new Callback {
            Size = (uint)Marshal.SizeOf<Callback>(), Fn = Marshal.GetFunctionPointerForDelegate(callback),
            Drop = Marshal.GetFunctionPointerForDelegate(drop)
        };
        Check(Fn<On>(fw, 16)(instance, Parent.Event_navigated, ref cb, out var sub));
        try
        {
            Check(Click());
            Require(calls == 0 && parent.Get_selected() == 701);
            Check(Fn<Pump>(engine, 5)(app, 0, out _));
            Require(calls == 1 && received == new Parent.navigated_Args(701, Role.editor, "Display"));
        }
        finally
        {
            Check(Fn<Release>(fw, 18)(sub));
            GC.KeepAlive(callback);
            GC.KeepAlive(drop);
        }
        Check(Click());
        Check(Fn<Pump>(engine, 5)(app, 0, out _));
        Require(calls == 1 && drops == 1);
        Require(parent.Remove_users(701, 3) == 4 && Click() == -15);
    }

    private void Run()
    {
        Check(Fn<Create>(engine, 4)(IntPtr.Zero, out var app));
        Check(Fn<Window>(engine, 8)(app, IntPtr.Zero, out var window));
        var bytes = File.ReadAllBytes("parent.uib");
        var pin = GCHandle.Alloc(bytes, GCHandleType.Pinned);
        ulong bundle;
        try
        {
            var view = new Bytes { Ptr = pin.AddrOfPinnedObject(), Length = (nuint)bytes.Length };
            Check(Fn<Load>(fw, 0)(app, view, out bundle));
        }
        finally { pin.Free(); }
        var comp = Parent.Find(this, new VeylBundle(bundle));
        using (var parent = Parent.Mount(this, new VeylWindow(window), comp))
        {
            Exercise(parent, app);
        }
        foreach (var handle in new[] {comp.Handle, bundle, window, app}) Check(Fn<Release>(engine, 1)(handle));
        Check(Fn<Count>(debug, 0)(out var live));
        Require(live == 0);
    }

    static void Main(string[] args)
    {
        var lib = NativeLibrary.Load(Path.GetFullPath(args[0]));
        var get = Marshal.GetDelegateForFunctionPointer<VeylData.GetApi>(NativeLibrary.GetExport(lib, "veyl_get_api"));
        new Host(get).Run();
        NativeLibrary.Free(lib);
    }
}
