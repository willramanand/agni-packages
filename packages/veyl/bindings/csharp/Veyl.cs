// C# runtime veneer contract for generated Veyl.Generated component wrappers.
// SPDX-License-Identifier: Apache-2.0 OR MIT
#nullable enable

using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

namespace Veyl.Runtime
{
    public sealed class VeylException : Exception
    {
        public uint StatusCode { get; }
        public VeylException(uint statusCode, string message) : base(message)
        {
            StatusCode = statusCode;
        }
    }

    public readonly struct VeylBundle : IDisposable
    {
        public ulong Handle { get; }
        public VeylBundle(ulong handle) => Handle = handle;
        public void Dispose() { }
    }

    public readonly struct VeylWindow : IDisposable
    {
        public ulong Handle { get; }
        public VeylWindow(ulong handle) => Handle = handle;
        public void Dispose() { }
    }

    public readonly struct VeylComponent : IDisposable
    {
        public ulong Handle { get; }
        public VeylComponent(ulong handle) => Handle = handle;
        public void Dispose() { }
    }

    public interface IVeylHost
    {
        VeylComponent FindComponent(VeylBundle bundle, string qualifiedName, ulong interfaceHash);
        ulong Mount(VeylWindow window, VeylComponent component);
        void Unmount(ulong instanceHandle);
        bool GetBool(ulong instanceHandle, uint slot);
        void SetBool(ulong instanceHandle, uint slot, bool value);
        long GetI64(ulong instanceHandle, uint slot);
        void SetI64(ulong instanceHandle, uint slot, long value);
        double GetF64(ulong instanceHandle, uint slot);
        void SetF64(ulong instanceHandle, uint slot, double value);
        string GetString(ulong instanceHandle, uint slot);
        void SetString(ulong instanceHandle, uint slot, string value);
        void SetTheme(ulong instanceHandle, uint themeIndex, byte modeBits);
    }

    /// An SDK host opts in with the data table from the same runtime as its handles.
    public interface IVeylDataHost : IVeylHost
    {
        VeylData Data { get; }
    }

    public sealed class VeylCells
    {
        public ulong Revision { get; }
        public int TotalRows { get; }
        public bool Present { get; }
        public object?[] Values { get; }

        internal VeylCells(ulong revision, int totalRows, bool present, object?[] values)
            => (Revision, TotalRows, Present, Values) = (revision, totalRows, present, values);
    }

    /// Synchronous Data 1.1 calls. Cell values are bool, long, double, string or null.
    /// Input strings remain pinned only through the call. Output strings are copied.
    public sealed class VeylData
    {
        private const int TooSmall = -14;
        private static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);

        [StructLayout(LayoutKind.Sequential)]
        private struct Header
        {
            public uint Size, Major, Minor, Reserved;
            public ulong Caps;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct Table
        {
            public Header Header;
            public IntPtr SetList, SetValue, Patch, ReadRange;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct Text { public IntPtr Ptr; public nuint Length; }

        [StructLayout(LayoutKind.Explicit, Size = 24)]
        private struct Cell
        {
            [FieldOffset(0)] public uint Tag;
            [FieldOffset(8)] public byte Boolean;
            [FieldOffset(8)] public long Integer;
            [FieldOffset(8)] public double Number;
            [FieldOffset(8)] public Text Text;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct ValueDesc
        {
            public uint Size, Width;
            public ulong Hash, Revision;
            public IntPtr Values;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct ListDesc
        {
            public uint Size, Width;
            public ulong Hash;
            public nuint Count;
            public IntPtr Values;
            public Text Key;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct PatchDesc
        {
            public uint Size, Operation;
            public Text Key;
            public ValueDesc Data;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct RangeDesc
        {
            public uint Size, Width;
            public ulong Hash, Revision;
            public nuint First, Count;
            public IntPtr Values;
            public nuint ValueCapacity;
            public IntPtr Bytes;
            public nuint ByteCapacity;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct RangeInfo
        {
            public uint Size, Present;
            public ulong Revision;
            public nuint Total, Rows, ValueCount, ByteCount;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct Event
        {
            public uint Size, Id;
            public ulong Instance;
            public uint Slot, Origin;
            public ulong Revision;
            public IntPtr Arguments;
            public uint Count, Reserved;
        }

        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        private delegate int SetValueFn(ulong instance, uint slot, ref ValueDesc desc, out ulong revision);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        private delegate int SetListFn(ulong instance, uint slot, ref ListDesc desc, out ulong revision);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        private delegate int PatchFn(ulong instance, uint slot, ref PatchDesc desc, out ulong revision);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        private delegate int ReadRangeFn(ulong instance, uint slot, ref RangeDesc desc, ref RangeInfo info);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        public delegate int GetApi(uint kind, uint major, uint size, out IntPtr table);

        private readonly SetValueFn _setValue;
        private readonly SetListFn _setList;
        private readonly PatchFn _patch;
        private readonly ReadRangeFn _readRange;

        private static uint Size<T>() where T : struct => checked((uint)Marshal.SizeOf<T>());

        private static void Check(int status)
        {
            if (status != 0)
                throw new VeylException(unchecked((uint)status), $"Veyl data operation failed with status {status}");
        }

        /// getApi must be the runtime's veyl_get_api. Keep that library loaded for this object's lifetime.
        public VeylData(GetApi getApi)
        {
            Check(getApi(4, 1, Size<Table>(), out var raw));
            if (raw == IntPtr.Zero) throw new InvalidOperationException("Null Veyl data table");
            var header = Marshal.PtrToStructure<Header>(raw);
            if (header.Size < Size<Table>() || header.Major != 1 || header.Minor < 1) Check(-4);
            var table = Marshal.PtrToStructure<Table>(raw);
            _setList = Marshal.GetDelegateForFunctionPointer<SetListFn>(table.SetList);
            _setValue = Marshal.GetDelegateForFunctionPointer<SetValueFn>(table.SetValue);
            _patch = Marshal.GetDelegateForFunctionPointer<PatchFn>(table.Patch);
            _readRange = Marshal.GetDelegateForFunctionPointer<ReadRangeFn>(table.ReadRange);
        }

        private sealed class Pins : IDisposable
        {
            private readonly List<GCHandle> _handles = new List<GCHandle>();

            public IntPtr Pin(Array array)
            {
                if (array.Length == 0) return IntPtr.Zero;
                var handle = GCHandle.Alloc(array, GCHandleType.Pinned);
                _handles.Add(handle);
                return handle.AddrOfPinnedObject();
            }

            public Text Encode(string s)
            {
                var bytes = Utf8.GetBytes(s);
                return new Text { Ptr = Pin(bytes), Length = (nuint)bytes.Length };
            }

            public IntPtr Pack(object?[] values)
            {
                if (values.Length > 262144) Check(-10);
                var cells = new Cell[values.Length];
                for (int i = 0; i < values.Length; ++i)
                {
                    cells[i] = values[i] switch
                    {
                        null => default,
                        bool b => new Cell { Tag = 1, Boolean = b ? (byte)1 : (byte)0 },
                        long n => new Cell { Tag = 2, Integer = n },
                        double n => new Cell { Tag = 3, Number = n },
                        string s => new Cell { Tag = 4, Text = Encode(s) },
                        _ => throw new ArgumentException("Unsupported Veyl cell type", nameof(values))
                    };
                }
                return Pin(cells);
            }

            public void Dispose()
            {
                foreach (var item in _handles) item.Free();
                _handles.Clear();
            }
        }

        private static object? Copy(Cell cell)
        {
            switch (cell.Tag)
            {
                case 0: return null;
                case 1: return cell.Boolean != 0;
                case 2: return cell.Integer;
                case 3: return cell.Number;
                case 4:
                    int length = checked((int)cell.Text.Length);
                    if (length == 0) return string.Empty;
                    var bytes = new byte[length];
                    Marshal.Copy(cell.Text.Ptr, bytes, 0, length);
                    return Utf8.GetString(bytes);
                default: throw new VeylException(unchecked((uint)-6), "Invalid Veyl cell type");
            }
        }

        /// Pass only a live VeylEvent pointer during its callback. No borrowed bytes are retained.
        public static object?[] CopyEvent(IntPtr borrowed, uint expectedId)
        {
            if (borrowed == IntPtr.Zero || Marshal.ReadInt32(borrowed) < Size<Event>()) Check(-1);
            var evt = Marshal.PtrToStructure<Event>(borrowed);
            if (evt.Slot != uint.MaxValue || evt.Id != expectedId || evt.Count > 262144 ||
                (evt.Count != 0 && evt.Arguments == IntPtr.Zero)) Check(-5);
            var result = new object?[evt.Count];
            for (int i = 0; i < result.Length; ++i)
                result[i] = Copy(Marshal.PtrToStructure<Cell>(IntPtr.Add(evt.Arguments, i * Marshal.SizeOf<Cell>())));
            return result;
        }

        public ulong SetCells(ulong handle, uint slot, ulong hash, object?[] values, ulong expected = 0)
        {
            using var pins = new Pins();
            var d = new ValueDesc { Size = Size<ValueDesc>(), Width = (uint)values.Length,
                Hash = hash, Revision = expected, Values = pins.Pack(values) };
            Check(_setValue(handle, slot, ref d, out var revision));
            return revision;
        }

        public ulong ClearRecord(ulong handle, uint slot, ulong hash, uint width, ulong expected = 0)
        {
            var d = new ValueDesc { Size = Size<ValueDesc>(), Width = width, Hash = hash, Revision = expected };
            Check(_setValue(handle, slot, ref d, out var revision));
            return revision;
        }

        public ulong SetRows(ulong handle, uint slot, ulong hash, string key, uint width, object?[] values)
        {
            if (width == 0 || values.Length % width != 0) throw new ArgumentException("Partial Veyl row");
            using var pins = new Pins();
            var d = new ListDesc { Size = Size<ListDesc>(), Width = width, Hash = hash,
                Count = (nuint)values.Length / width, Values = pins.Pack(values), Key = pins.Encode(key) };
            Check(_setList(handle, slot, ref d, out var revision));
            return revision;
        }

        public ulong Patch(ulong handle, uint slot, ulong hash, string key, bool remove, object?[] values, ulong expected = 0)
        {
            using var pins = new Pins();
            var d = new PatchDesc { Size = Size<PatchDesc>(), Operation = remove ? 2u : 1u,
                Key = pins.Encode(key), Data = new ValueDesc { Size = Size<ValueDesc>(), Width = (uint)values.Length,
                    Hash = hash, Revision = expected, Values = pins.Pack(values) } };
            Check(_patch(handle, slot, ref d, out var revision));
            return revision;
        }

        public VeylCells ReadCells(ulong handle, uint slot, ulong hash, uint width, int first, int count, ulong expected = 0)
        {
            if (first < 0 || count < 0) throw new ArgumentOutOfRangeException();
            var d = new RangeDesc { Size = Size<RangeDesc>(), Width = width, Hash = hash,
                Revision = expected, First = (nuint)first, Count = (nuint)count };
            var info = new RangeInfo { Size = Size<RangeInfo>() };
            var result = _readRange(handle, slot, ref d, ref info);
            if (result != TooSmall) Check(result);
            if (info.ValueCount > 262144 || info.ByteCount > 16777216) Check(-10);
            var values = new object?[(int)info.ValueCount];
            if (result == TooSmall)
            {
                using var pins = new Pins();
                var cells = new Cell[values.Length];
                d.Revision = info.Revision;
                d.ValueCapacity = info.ValueCount;
                d.ByteCapacity = info.ByteCount;
                d.Values = pins.Pin(cells);
                d.Bytes = pins.Pin(new byte[(int)info.ByteCount]);
                Check(_readRange(handle, slot, ref d, ref info));
                if (info.ValueCount != d.ValueCapacity || info.ByteCount != d.ByteCapacity) Check(-18);
                for (int i = 0; i < values.Length; ++i) values[i] = Copy(cells[i]);
            }
            return new VeylCells(info.Revision, checked((int)info.Total), info.Present != 0, values);
        }
    }

    public sealed class VeylInstance : IDisposable
    {
        private readonly IVeylHost _host;
        private readonly ulong _handle;
        private bool _disposed;

        public VeylInstance(IVeylHost host, ulong handle)
        {
            _host = host ?? throw new ArgumentNullException(nameof(host));
            _handle = handle;
        }

        public static VeylComponent FindComponent(IVeylHost host, VeylBundle bundle, string name, ulong hash)
            => host.FindComponent(bundle, name, hash);

        public static VeylInstance Mount(IVeylHost host, VeylWindow window, VeylComponent component)
            => new VeylInstance(host, host.Mount(window, component));

        private VeylData Data => _disposed
            ? throw new ObjectDisposedException(nameof(VeylInstance))
            : (_host as IVeylDataHost)?.Data ?? throw new VeylException(unchecked((uint)-9), "Data 1.1 unavailable");

        public ulong SetCells(uint slot, ulong hash, object?[] values, ulong expected = 0)
            => Data.SetCells(_handle, slot, hash, values, expected);
        public ulong ClearRecord(uint slot, ulong hash, uint width, ulong expected = 0)
            => Data.ClearRecord(_handle, slot, hash, width, expected);
        public ulong SetRows(uint slot, ulong hash, string key, uint width, object?[] values)
            => Data.SetRows(_handle, slot, hash, key, width, values);
        public ulong Patch(uint slot, ulong hash, string key, bool remove, object?[] values, ulong expected = 0)
            => Data.Patch(_handle, slot, hash, key, remove, values, expected);
        public VeylCells ReadCells(uint slot, ulong hash, uint width, int first, int count, ulong expected = 0)
            => Data.ReadCells(_handle, slot, hash, width, first, count, expected);

        public bool GetBool(uint slot) => _host.GetBool(_handle, slot);
        public void SetBool(uint slot, bool value) => _host.SetBool(_handle, slot, value);
        public long GetI64(uint slot) => _host.GetI64(_handle, slot);
        public void SetI64(uint slot, long value) => _host.SetI64(_handle, slot, value);
        public double GetF64(uint slot) => _host.GetF64(_handle, slot);
        public void SetF64(uint slot, double value) => _host.SetF64(_handle, slot, value);
        public string GetString(uint slot) => _host.GetString(_handle, slot);
        public void SetString(uint slot, string value) => _host.SetString(_handle, slot, value);
        public void SetTheme(uint themeIndex, byte modeBits = 0) => _host.SetTheme(_handle, themeIndex, modeBits);

        public void Dispose()
        {
            if (!_disposed)
            {
                _disposed = true;
                _host.Unmount(_handle);
            }
        }
    }
}
