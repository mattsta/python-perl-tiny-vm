# Evaluates expressions for python_perl_tiny_vm.verification.
#
# Reads a JSON array of {source, inputs} on STDIN and writes a JSON array of
# {scalar, list, error}. Every expression runs twice, once per calling context, with
# freshly assigned variables each time.
use strict;
use warnings;
use JSON::PP ();

package Case;
our ($val, @val, $prt, @prt, @raw, $count, $format, $index, $valPt, $byte_order);
our ($self, $tag, $tagInfo, $OS);

sub value {
    my ($encoded) = @_;
    return [map { value($_) } @$encoded] if ref $encoded eq 'ARRAY';
    return $encoded unless ref $encoded eq 'HASH';
    return unpack('d>', pack('H*', $encoded->{double})) if exists $encoded->{double};
    return !!$encoded->{boolean} if exists $encoded->{boolean};
    my $hash = $encoded->{hash};
    return { map { $_ => value($hash->{$_}) } keys %$hash };
}

sub assign {
    my ($inputs) = @_;
    ($val, $prt, $count, $format, $index, $valPt, $byte_order, $tag) = ();
    (@val, @prt, @raw) = ();
    $self = {};
    for my $name (keys %$inputs) {
        my $encoded = $inputs->{$name};
        my @values = map { value($_) } ref $encoded eq 'ARRAY' ? @$encoded : ($encoded);
        if ($name =~ /^\$\$self((?:\{[^{}]*\})+)$/) {
            my @keys = $1 =~ /\{([^{}]*)\}/g;
            my $last = pop @keys;
            my $node = $self;
            $node = $node->{$_} ||= {} for @keys;
            $node->{$last} = $values[0];
            next;
        }
        next unless $name =~ /^([\$\@])(\w+)$/;
        my ($sigil, $variable) = ($1, $2);
        no strict 'refs';
        if ($sigil eq '@' or ref $encoded eq 'ARRAY') {
            @{"Case::$variable"} = @values;
        }
        else {
            ${"Case::$variable"} = $values[0];
        }
    }
}

# What the value being rendered is inside of. Data that refers to itself has no end, and the VM
# refuses it, so nothing more is rendered after the first such place.
our (%around, $is_endless);

sub render {
    my ($value) = @_;
    return undef unless defined $value;
    my $type = ref $value or return "$value";
    return ['CYCLE'] if $is_endless ||= exists $around{$value};
    local $around{$value} = 1;
    return [$type, render($$value)] if $type eq 'SCALAR' or $type eq 'REF';
    return [$type, map { render($_) } @$value] if $type eq 'ARRAY';
    # the order of a hash is random
    return [$type, map { ($_, render($value->{$_})) } sort keys %$value] if $type eq 'HASH';
    return [$type];
}

# Without "strict", a string used as a reference names a global variable. Forget these, so that
# one expression cannot affect the next.
sub forget {
    no strict 'refs';
    our %known;
    %known = map { $_ => 1 } keys %Case::, 'known' unless %known;
    delete $Case::{$_} for grep { !$known{$_} } keys %Case::;
    # digits belong to the main package
    undef @{"main::$_"}, undef %{"main::$_"} for 0 .. 99;
}

sub evaluate {
    my ($source, $wantarray) = @_;
    my $code = "no strict; no warnings; use feature 'unicode_strings'; $source\n;";
    # Localize $_ so one expression cannot affect the next.
    local $_;
    local $SIG{ALRM} = sub { die "timed out\n" };
    alarm 5;
    my @result = $wantarray ? CORE::eval($code) : scalar CORE::eval($code);
    my $error = $@;
    alarm 0;
    return ($error, @result);
}

package main;

binmode STDIN,  ':raw';
binmode STDOUT, ':raw';
my $json  = JSON::PP->new->ascii->allow_nonref;
my $cases = $json->decode(do { local $/; <STDIN> });
my @outcomes;
for my $case (@$cases) {
    $Case::is_endless = 0;
    Case::forget();
    Case::assign($case->{inputs});
    my ($scalar_error, $scalar) = Case::evaluate($case->{source}, 0);
    Case::assign($case->{inputs});
    my ($list_error, @list) = Case::evaluate($case->{source}, 1);
    my $error = $scalar_error || $list_error;
    $error =~ s/ at \(eval \d+\) line \d+.*//s if $error;
    push @outcomes, {
        scalar => Case::render($scalar),
        list   => [map { Case::render($_) } @list],
        error  => $error || undef,
    };
}
print $json->encode(\@outcomes);
