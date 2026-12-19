using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using Veyl.Generated;
using Veyl.Runtime;
using app.types;

// The C# SDK accepts an application-owned IVeylDataHost. Resolve the
// versioned API tables from the SDK headers once on this x64 host.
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
    private delegate int Theme(ulong inst, uint index, byte mode);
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
            Data.ReadCells(handle, UserCard.Slot_users, UserCard.InterfaceHash, 4, 0, 1);
            throw new Exception("Read of unmounted rows succeeded");
        }
        catch (VeylException e) when (e.StatusCode == unchecked((uint)-2)) { }
        Check(Fn<Release>(engine, 1)(handle));
        instance = 0;
    }

    private T Read<T>(ulong handle, uint slot) =>
        (T)Data.ReadCells(handle, slot, UserCard.InterfaceHash, 1, 0, 1).Values[0]!;
    private void Write(ulong handle, uint slot, object value) =>
        Data.SetCells(handle, slot, UserCard.InterfaceHash, new[] {value});

    public long GetI64(ulong handle, uint slot) => Read<long>(handle, slot);
    public void SetI64(ulong handle, uint slot, long value) => Write(handle, slot, value);
    public bool GetBool(ulong handle, uint slot) => Read<bool>(handle, slot);
    public void SetBool(ulong handle, uint slot, bool value) => Write(handle, slot, value);
    public double GetF64(ulong handle, uint slot) => Read<double>(handle, slot);
    public void SetF64(ulong handle, uint slot, double value) => Write(handle, slot, value);
    public string GetString(ulong handle, uint slot) => Read<string>(handle, slot);
    public void SetString(ulong handle, uint slot, string value) => Write(handle, slot, value);
    public void SetTheme(ulong handle, uint index, byte mode) => Check(Fn<Theme>(fw, 19)(handle, index, mode));

    private void Click(string name)
    {
        var label = Marshal.StringToCoTaskMemUTF8(name);
        try
        {
            var view = new Bytes {Ptr = label, Length = (nuint)Encoding.UTF8.GetByteCount(name)};
            Check(Fn<Activate>(debug, 2)(instance, view));
        }
        finally { Marshal.FreeCoTaskMem(label); }
    }

    private void Exercise(UserCard card, ulong app)
    {
        Require((int)UserRole.viewer == 0 && (int)UserRole.editor == 1 &&
                (int)UserRole.administrator == 2);
        var row = new User(701, "Taylor", null, UserRole.viewer);
        ulong revision = card.Set_users(new[] {row});
        UserCard.picked_Args? received = null;
        int calls = 0, drops = 0;
        EventFn callback = (_, _, ptr) => {
            try { received = UserCard.DecodeEvent_picked(ptr); ++calls; return 0; }
            catch { return -11; } // Do not unwind managed exceptions through the native callback.
        };
        DropFn drop = (_, _) => ++drops;
        var cb = new Callback {
            Size = (uint)Marshal.SizeOf<Callback>(), Fn = Marshal.GetFunctionPointerForDelegate(callback),
            Drop = Marshal.GetFunctionPointerForDelegate(drop)
        };
        Check(Fn<On>(fw, 16)(instance, UserCard.Event_picked, ref cb, out var sub));
        try
        {
            for (int i = 0; i < 3; ++i)
            {
                if (i > 0)
                {
                    row = row with {
                        role = i == 1 ? UserRole.editor : UserRole.administrator,
                        email = i == 1 ? "taylor@example.org" : ""
                    };
                    revision = card.Upsert_users(row, revision);
                }
                var page = card.Read_users(0, 1, revision);
                Require(page.TotalRows == 1 && page.Rows.Length == 1 && page.Rows[0] == row);
                Click(row.name);
                Require(calls == i && card.Get_selected() == row.id);
                Check(Fn<Pump>(engine, 5)(app, 0, out _));
                Require(calls == i + 1 && received == new UserCard.picked_Args(row.id, row.role, row.email));
            }
        }
        finally
        {
            Check(Fn<Release>(fw, 18)(sub));
            GC.KeepAlive(callback);
            GC.KeepAlive(drop);
        }
        Click(row.name);
        Check(Fn<Pump>(engine, 5)(app, 0, out _));
        Require(calls == 3 && drops == 1);
        card.Remove_users(row.id, revision);
    }

    private void Run()
    {
        var release = Fn<Release>(engine, 1);
        var handles = new System.Collections.Generic.Stack<ulong>();
        try
        {
            Check(Fn<Create>(engine, 4)(IntPtr.Zero, out var app));
            handles.Push(app);
            Check(Fn<Window>(engine, 8)(app, IntPtr.Zero, out var window));
            handles.Push(window);
            var bytes = File.ReadAllBytes("users.uib");
            var pin = GCHandle.Alloc(bytes, GCHandleType.Pinned);
            ulong bundle;
            try
            {
                var view = new Bytes { Ptr = pin.AddrOfPinnedObject(), Length = (nuint)bytes.Length };
                Check(Fn<Load>(fw, 0)(app, view, out bundle));
            }
            finally { pin.Free(); }
            handles.Push(bundle);
            var comp = UserCard.Find(this, new VeylBundle(bundle));
            handles.Push(comp.Handle);
            using var card = UserCard.Mount(this, new VeylWindow(window), comp);
            Exercise(card, app);
        }
        finally
        {
            while (handles.Count != 0) Check(release(handles.Pop()));
        }
        Check(Fn<Count>(debug, 0)(out var live));
        Require(live == 0);
        Console.WriteLine("C# app.UserCard passed 3 typed events, 3 roles, null/value/empty email, zero live handles");
    }

    static void Main(string[] args)
    {
        var lib = NativeLibrary.Load(Path.GetFullPath(args[0]));
        try
        {
            var get = Marshal.GetDelegateForFunctionPointer<VeylData.GetApi>(NativeLibrary.GetExport(lib, "veyl_get_api"));
            new Host(get).Run();
        }
        finally { NativeLibrary.Free(lib); }
    }
}
