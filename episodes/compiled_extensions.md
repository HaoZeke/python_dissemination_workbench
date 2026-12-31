---
title: "Compiled Extensions: The Shared Object Pipeline"
teaching: 35
exercises: 15
---

::: questions
-   How does the Python ecosystem distribute high-performance binaries
    to users?
-   What distinguishes a "Source Distribution" from a "Binary Wheel"?
-   What role does `cibuildwheel`{.verbatim} play in software
    distribution?
:::

::: objectives
-   Compile a Fortran computational kernel into a Python extension
    module with `f2py`{.verbatim} and inspect its generated Meson build
    files.
-   Explain how compiled shared objects are installed into
    `site-packages`{.verbatim} and orchestrated by build backends such
    as `meson-python`{.verbatim}.
-   Describe how `cibuildwheel`{.verbatim} and the Manylinux standard
    produce portable binary wheels across platforms.
:::

## The shared object reality

In the domain of scientific Python, "packaging" often refers effectively
to "binary distribution." Users installing libraries such as
`numpy`{.verbatim}, `torch`{.verbatim}, or `openblas`{.verbatim}
typically download compiled artifacts rather than pure Python scripts.

Inside the `site-packages` directory, those compiled artifacts reside in
**shared object** files (`.so` on Linux, `.dylib` on macOS, `.dll` on
Windows). Python functions primarily as the interface.

To distribute high-performance code effectively, one must master the
pipeline that generates these artifacts consisting of

Translation
:   Generating C wrappers for Fortran/C++ code.

Compilation
:   Transforming source code into shared objects.

Bundling
:   Packaging shared objects into Wheels (`.whl`).

![Flowchart showing f2py converting Fortran source into C wrappers, which are then compiled into a shared object](fig/compiled-extension-flow.png){alt="Flowchart showing f2py converting Fortran source into C wrappers, which are then compiled into a shared object"}

## The computational kernel in Fortran

We begin with a computational kernel. In physical chemistry, calculating
the Euclidean distance between atomic coordinates is a core operation.

Create `src/chemlib/geometry.f90`{.verbatim}:

``` {.f90 tangle="data/chemlib/src/chemlib/geometry.f90"}
subroutine calc_distance(n, r_a, r_b, dist)
    implicit none
    integer, intent(in) :: n
    real(8), intent(in), dimension(n) :: r_a, r_b
    real(8), intent(out) :: dist

    !f2py intent(hide) :: n
    !f2py intent(in) :: r_a, r_b
    !f2py intent(out) :: dist

    integer :: i
    dist = 0.0d0
    do i = 1, n
        dist = dist + (r_a(i)-r_b(i))**2
    end do
    dist = sqrt(dist)
end subroutine calc_distance
```

Compile the Fortran file directly with `f2py`.

``` bash
cd src/chemlib/
uv run f2py -c geometry.f90 -m tmp
```

Which generates `tmp.cpython*.so` (or `.dll` on Windows). We can try
this out.

``` python
❯ python
Python 3.14.2 (main, Jan  2 2026, 14:27:39) [GCC 15.2.1 20251112] on linux
Type "help", "copyright", "credits" or "license" for more information.
>>> import tmp
>>> tmp.calc_distance([0.,0.,0.], [1.,1.,1.])
1.7320508075688772
```

::: challenge
## Challenge: Validate the result

Can you make sure the results are correct? Since the package still lives
in the working directory rather than an installed environment, a simple
`assert`{.verbatim} suffices.

::: solution
``` python
import numpy as np
import tmp
fort_result=tmp.calc_distance([0.,0.,0.], [1.,1.,1.])
np_base = np.linalg.norm(np.asarray([0,0,0])-np.asarray([1,1,1]))
np.float64(1.7320508075688772)
assert(np_base==fort_result)
```
:::
:::

## Considering "installable" variants with `meson`

The **problem** with the setup so far is that the compiled extension
doesn't get "installed" into `site-packages`{.verbatim}. To work around
this, it helps to first take a look behind the curtain. `f2py` with the
`--build-dir` option will output the intermediate build files.

``` bash
cd src/chemlib
uv run f2py -c geometry.f90 -m tmp --build-dir tmp_out
```

::: spoiler
### Build output

``` bash
❯ f2py -c geometry.f90 -m tmp --build-dir tmp_out
Cannot use distutils backend with Python>=3.12, using meson backend instead.
Using meson backend
Will pass --lower to f2py
See https://numpy.org/doc/stable/f2py/buildtools/meson.html
Reading fortran codes...
    Reading file 'geometry.f90' (format:free)
Post-processing...
  character_backward_compatibility_hook
Post-processing (stage 2)...
Building modules...
    Building module "tmp"...
    Generating possibly empty wrappers"
    Maybe empty "tmp-f2pywrappers.f"
        Constructing wrapper function "calc_distance"...
          dist = calc_distance(r_a,r_b)
    Wrote C/API module "tmp" to file "./tmpmodule.c"
The Meson build system
Version: 1.10.1
Source dir: /path/to/chemlib/src/chemlib/tmp_out
Build dir: /path/to/chemlib/src/chemlib/tmp_out/bbdir
Build type: native build
Project name: tmp
Project version: 0.1
Fortran compiler for the host machine: gfortran (gcc 15.2.1 "GNU Fortran (GCC) 15.2.1 20260103")
Fortran linker for the host machine: gfortran ld.bfd 2.45.1
C compiler for the host machine: cc (gcc 15.2.1 "cc (GCC) 15.2.1 20260103")
C linker for the host machine: cc ld.bfd 2.45.1
Host machine cpu family: x86_64
Host machine cpu: x86_64
Program /usr/bin/python found: YES (/usr/bin/python)
Found pkg-config: YES (/usr/bin/pkg-config) 2.5.1
Build targets in project: 1

Found ninja-1.13.2 at /usr/bin/ninja
INFO: autodetecting backend as ninja                                    
INFO: calculating backend command to run: /usr/bin/ninja -C /path/to/chemlib/src/chemlib/tmp_out/bbdir
ninja: Entering directory `/path/to/chemlib/src/chemlib/tmp_out/bbdir'
[7/7] Linking target tmp.cpython-314-x86_64-linux-gnu.so
```
:::

Which we can then inspect..

``` bash
cd data/chemlib/src/chemlib
ls tmp_out
```

``` bash
bbdir
geometry.f90
meson.build
tmp-f2pywrappers.f
tmpmodule.c
```

The intermediate involves a `meson.build` !

``` bash
cat data/chemlib/src/chemlib/tmp_out/meson.build 
```

::: spoiler
### Generated `meson.build`

``` meson
project('tmp',
        ['c', 'fortran'],
        version : '0.1',
        meson_version: '>= 1.1.0',
        default_options : [
                            'warning_level=1',
                            'buildtype=release'
                          ])
fc = meson.get_compiler('fortran')

py = import('python').find_installation('''/usr/bin/python''', pure: false)
py_dep = py.dependency()

incdir_numpy = run_command(py,
  ['-c', 'import os; os.chdir(".."); import numpy; print(numpy.get_include())'],
  check : true
).stdout().strip()

incdir_f2py = run_command(py,
    ['-c', 'import os; os.chdir(".."); import numpy.f2py; print(numpy.f2py.get_include())'],
    check : true
).stdout().strip()

inc_np = include_directories(incdir_numpy)
np_dep = declare_dependency(include_directories: inc_np)

incdir_f2py = incdir_numpy / '..' / '..' / 'f2py' / 'src'
inc_f2py = include_directories(incdir_f2py)
fortranobject_c = incdir_f2py / 'fortranobject.c'

inc_np = include_directories(incdir_numpy, incdir_f2py)
# gh-25000
quadmath_dep = fc.find_library('quadmath', required: false)

py.extension_module('tmp',
                     [
                     '''geometry.f90''',
                     '''tmpmodule.c''',
                     '''tmp-f2pywrappers.f''',
                     fortranobject_c
                     ],
                     include_directories: [
                     inc_np,
                     ],
                     objects: [
                     ],
                     dependencies : [
                     py_dep,
                     quadmath_dep,
                     ],
                     install : true)
```
:::

We could take inspiration from this, generate sources, and link them
together:

``` meson
f2py_prog = find_program('f2py')
# Generate Wrappers
geometry_source = custom_target('geometrymodule.c',
  input : ['src/chemlib/geometry.f90'],
  output : ['geometrymodule.c', 'geometry-f2pywrappers.f'],
  command : [f2py_prog, '-m', 'geometry', '@INPUT@', '--build-dir', '@OUTDIR@']
)
```

A pattern commonly used in SciPy for instance. Here we will consider a
less tool-heavy approach though build backends such as
`meson-python`{.verbatim}, `scikit-build-core`{.verbatim}, and
`setuptools`{.verbatim} orchestrate complex builds.

### The "manual" install

For now, let's consider falling back to what we learned about
installation.

::: challenge
## Challenge: The site-packages hack

Your goal: Make the `tmp` module importable from any directory within
the current environment.

Locate the active `site-packages` directory for your current
environment.

Copy the compiled `.so` (or `.pyd`) file into that directory.

Change your directory to `$HOME` so Python loads the installed copy
rather than the local file.

Launch Python and attempt to `import tmp`.

::: hint
Find the install location with:

``` bash
uv run python -c "import site; print(site.getsitepackages()[0])"
```
:::

::: solution
``` bash
# 1. Get the path
SITE_PACKAGES=$(uv run python -c "import site; print(site.getsitepackages()[0])")

# 2. Copy the artifact
cp src/chemlib/tmp.cpython*.so "$SITE_PACKAGES/"

# 3. Move away and test
cd ~ && uv run python -c "import tmp; print(tmp.calc_distance([0,0,0], [1,1,1]))"
```
:::
:::

This manual exercise mimics exactly how libraries like
`openblas`{.verbatim}, `metatensor`{.verbatim}, and `torch`{.verbatim}
operate. If you examine their installed folders, you will find large
compiled shared objects.

Their Python files (`__init__.py`{.verbatim}) act as thin wrappers that
load those compiled shared objects. For example, a defensive package
wrapper looks like this:

``` python
try:
    from . import _geometry_backend
except ImportError:  # Logic to handle missing binaries or wrong platforms
    raise ImportError("Could not load the compiled extension!")


def calc_distance(a, b):  # Pure Python type checking before passing to Fortran
    return _geometry_backend.calc_distance(a, b)
```

## The wheelhouse

We now possess a working shared object. However, a critical flaw
remains: **Portability**.

The `.so` file you just generated links against:

-   The specific version of Python on your machine.
-   The system C library (glibc) on your machine.
-   The CPU architecture (`x86_64`, `ARM64`) of your machine.

Sending this file to a colleague on Windows or a different Linux
distribution causes an import crash.

To avoid crashes across Windows and Linux without asking users to
install a Fortran compiler and run `f2py`, maintainers use
`cibuildwheel` to distribute prebuilt binaries.

A "Wheel" (`.whl`) is a ZIP archive containing the artifacts we just
manually moved. To support users across platforms, we generate wheels
for every combination of:

-   Operating systems for wheels (Windows, macOS, Linux)
-   Python versions (3.10, 3.11, 3.12, 3.13, 3.14)
-   CPU architectures (x86_64, arm64)

Tools such as `cibuildwheel` automate wheel builds across every
operating system, Python version, and architecture combination. They
spin up isolated environments (often using Docker or virtual machines),
compile the code, fix the library linkages (bundling dependencies), and
produce the final artifacts.

![Diagram of cibuildwheel compiling code, bundling dependencies, and uploading binary wheel artifacts to PyPI](fig/cibuildwheel-matrix.png){alt="Diagram of cibuildwheel compiling code, bundling dependencies, and uploading binary wheel artifacts to PyPI"}

::: challenge
## Challenge: Conceptualizing the pipeline

Suppose you upload binary wheel artifacts for `chemlib` to PyPI, and a
Windows user hits a Dynamic Link Library (DLL) error:

"ImportError: DLL load failed: The specified module could not be found."

Based on today's lesson, what likely went wrong?

1.  The Python code has a syntax error.
2.  The user's computer lacks a Fortran compiler.
3.  The specific shared object for their OS/Python version was missing
    or incompatible.

::: solution
Answer: 3.

The error "DLL load failed" implies the Python interpreter attempted to
load the shared object and failed. That failure occurs when the binary
wheel targets a different system, or when the wheel omits a required
system library. Installing a prebuilt wheel removes any need for a local
compiler (Option 2).
:::
:::

### Manylinux binary compatibility

On Linux, binary compatibility presents a challenge due to varying
system libraries (glibc). `cibuildwheel` addresses this by executing the
build inside a specialized Docker container (Manylinux). Building in
Manylinux links the compiled `.so` file against an older version of
glibc so the wheel runs across common Linux distributions.

::: challenge
## Challenge: Inspecting an artifact

1.  Go to the PyPI page for `metatomic`.
2.  You will observe a file ending in `.whl`.
3.  Treat this file as a ZIP archive (which it represents). Unzip it.
4.  Locate the `.so` (or `.pyd`) file inside.

**Reflection:** That binary file inside the archive is the artifact
users install and import. The Fortran source code effectively
disappears, becoming baked into the machine code of this shared object.
:::

::: keypoints
-   Scientific Python packages often distribute compiled binaries (`.so`
    files) wrapped by thin Python modules.
-   Installing a compiled package copies those binaries into
    `site-packages`{.verbatim}.
-   `cibuildwheel`{.verbatim} automates binary wheel builds across
    platforms so end users need no compiler.
:::
