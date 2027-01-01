program factorielle;

const
  N_MIN = 0;
  N_MAX = 12;

{ Renvoie n! (calcul par une boucle). }
function fact(n : integer) : longint;
var
  i : integer;
  r : longint;
begin
  r := 1;
  for i := 2 to n do
    r := r * i;
  fact := r;
end;

var
  n : integer;
begin
  write('Entrez n (0 a 12) : ');
  readln(n);
  while (n < N_MIN) or (n > N_MAX) do
  begin
    writeln('Erreur : n doit etre compris entre 0 et 12.');
    write('Entrez n (0 a 12) : ');
    readln(n);
  end;
  writeln(n, '! = ', fact(n));
end.
