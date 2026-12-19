using System;
using System.IO;
using System.Runtime.InteropServices;
using Veyl.Runtime;

class Host
{
    [StructLayout(LayoutKind.Sequential)]
    private struct Bytes { public IntPtr Ptr; public nuint Length; }
    private delegate int Create(IntPtr desc, out ulong app);
    private delegate int Window(ulong app, IntPtr desc, out ulong handle);
    private delegate int Load(ulong app, Bytes bytes, out ulong handle);
    private delegate int Find(ulong bundle, Bytes name, ulong hash, out ulong handle);
    private delegate int Mount(ulong window, ulong component, IntPtr desc, out ulong handle);
    private delegate int Release(ulong handle);
    static T Fn<T>(IntPtr table, int index) where T : Delegate
        => Marshal.GetDelegateForFunctionPointer<T>(Marshal.ReadIntPtr(table, 24 + IntPtr.Size * index));

    static void Ok(int st) { if (st != 0) throw new Exception(st.ToString()); }
    static void Require(bool b) { if (!b) throw new Exception("failed"); }
    static void Main(string[] args)
    {
        var eventData = Marshal.AllocHGlobal(48);
        for (int i = 0; i < 48; i += 4) Marshal.WriteInt32(eventData, i, 0);
        Marshal.WriteInt32(eventData, 48);
        try { VeylData.CopyEvent(eventData, 0); throw new Exception("wrong slot accepted"); }
        catch (VeylException e) { Require(e.StatusCode == unchecked((uint)-5)); }
        Marshal.WriteInt32(eventData, 16, -1);
        Require(VeylData.CopyEvent(eventData, 0).Length == 0);
        Marshal.FreeHGlobal(eventData);
        var lib = NativeLibrary.Load(Path.GetFullPath(args[0]));
        var get = Marshal.GetDelegateForFunctionPointer<VeylData.GetApi>(NativeLibrary.GetExport(lib, "veyl_get_api"));
        Ok(get(1, 1, 136, out var engine));
        Ok(get(2, 1, 192, out var fw));
        var data = new VeylData(get);
        Ok(Fn<Create>(engine, 4)(IntPtr.Zero, out var app));
        Ok(Fn<Window>(engine, 8)(app, IntPtr.Zero, out var window));
        var uib = File.ReadAllBytes(args[1]);
        var pin = GCHandle.Alloc(uib, GCHandleType.Pinned);
        Ok(Fn<Load>(fw, 0)(app, new Bytes {Ptr=pin.AddrOfPinnedObject(), Length=(nuint)uib.Length}, out var bun));
        pin.Free();
        var name = Marshal.StringToCoTaskMemUTF8("demo.Parent");
        var hash = Convert.ToUInt64(args[2], 16);
        Ok(Fn<Find>(fw, 2)(bun, new Bytes {Ptr=name, Length=11}, hash, out var comp));
        Marshal.FreeCoTaskMem(name);
        Ok(Fn<Mount>(fw, 3)(window, comp, IntPtr.Zero, out var inst));
        var values = new object?[] {701L, null, -7L, "Gäste — Guests"};
        Require(data.SetCells(inst, 0, hash, values, 1) == 2);
        var got = data.ReadCells(inst, 0, hash, 4, 0, 1, 2);
        Require(got.Present && got.Values[1] == null && (long)got.Values[2]! == -7L);
        Require((string)got.Values[3]! == "Gäste — Guests");
        Require(data.SetCells(inst, 5, hash, values, 1) == 2);
        Require(data.ClearRecord(inst, 5, hash, 4, 2) == 3);
        Require(!data.ReadCells(inst, 5, hash, 4, 0, 1, 3).Present);
        Require(data.SetRows(inst, 2, hash, "id", 4, values) == 2);
        values[1] = "guest@example.org";
        Require(data.Patch(inst, 2, hash, "id", false, values, 2) == 3);
        got = data.ReadCells(inst, 2, hash, 4, 0, 1, 3);
        Require((string)got.Values[1]! == "guest@example.org");
        Require(data.Patch(inst, 2, hash, "id", true, new object?[] {701L}, 3) == 4);
        Require(data.ReadCells(inst, 2, hash, 4, 0, 1, 4).TotalRows == 0);
        foreach (var handle in new[] {inst, comp, bun, window, app}) Ok(Fn<Release>(engine, 1)(handle));
        Console.WriteLine("Data 1.1 C# passed");
    }
}
